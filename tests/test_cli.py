import hashlib
import json
import math
import subprocess
import sys
from decimal import Decimal

import pytest

from meanbb import __version__, cli
from meanbb.data import Tick, load_ticks_csv
from meanbb.providers.deriv import DerivAccount, DerivSymbol


def test_module_cli_reports_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "meanbb", "--version"],
        capture_output=True,
        check=True,
        text=True,
    )

    assert result.stdout.strip() == __version__


def test_cli_aggregates_tick_csv_to_closed_bar_csv(tmp_path) -> None:
    source = tmp_path / "ticks.csv"
    output = tmp_path / "bars.csv"
    source.write_text(
        "symbol,epoch_ms,quote,receive_epoch_ms\nTEST,100,10,100\nTEST,1100,11,1100\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "aggregate-ticks",
            str(source),
            str(output),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        check=True,
        text=True,
    )

    assert "Wrote 2 closed bars" in result.stdout
    assert output.exists()


def test_cli_rejects_identical_input_and_output_paths(tmp_path) -> None:
    source = tmp_path / "ticks.csv"
    source.write_text(
        "symbol,epoch_ms,quote,receive_epoch_ms\nTEST,100,10,100\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "aggregate-ticks",
            str(source),
            str(source),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "input and output paths must be different" in result.stderr
    assert source.read_text(encoding="utf-8").endswith("TEST,100,10,100\n")


def test_cli_runs_research_only_backtest_and_writes_json_report(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "report.json"
    bars.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,1000,2000,100,100,100,100,1,1100,1100,0,raw_ticks\n"
        "TEST,1000,2000,3000,100,100,100,100,1,2100,2100,0,raw_ticks\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "backtest-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
            "--period",
            "2",
            "--spread-points",
            "0.5",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert "research-only replay report" in result.stdout
    assert report["status"] == "research_only"
    assert report["profitability_claim"] is False
    assert report["bar_count"] == 3
    assert report["config"]["spread_points"] == "0.5"
    assert report["performance"]["trade_count"] == 0
    assert report["incomplete"]["open_position_side"] is None


def test_cli_report_includes_completed_trade_details(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "report.json"
    prices = ["100"] * 19 + ["101", "90"] + ["100"] * 25
    header = (
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
    )
    rows = [
        f"TEST,1000,{index * 1000},{(index + 1) * 1000},{price},{price},"
        f"{price},{price},1,{index * 1000 + 100},{index * 1000 + 100},0,raw_ticks\n"
        for index, price in enumerate(prices)
    ]
    bars.write_text(header + "".join(rows), encoding="utf-8")

    subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "backtest-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))

    assert report["performance"]["trade_count"] == 1
    assert report["trades"][0]["side"] == "long"
    assert report["trades"][0]["exit_reason"] == "mean_cross"
    assert report["incomplete"]["open_position_side"] is None


def test_cli_backtest_rejects_gap_bars_and_does_not_write_report(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "report.json"
    bars.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,2000,3000,100,100,100,100,1,2100,2100,1,raw_ticks\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "backtest-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "gap before replay bar" in result.stderr
    assert not report_path.exists()


def test_cli_validates_all_walk_forward_and_robustness_scenarios(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "validation.json"
    header = (
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
    )
    rows = [
        f"TEST,1000,{index * 1000},{(index + 1) * 1000},100,100,100,100,"
        f"1,{index * 1000 + 100},{index * 1000 + 100},0,raw_ticks\n"
        for index in range(50)
    ]
    bars.write_text(header + "".join(rows), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "validate-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
            "--train-size",
            "25",
            "--validation-size",
            "10",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    baseline = next(
        item for item in report["parameter_scenarios"] if item["name"] == "baseline"
    )

    assert "walk-forward report" in result.stdout
    assert report["status"] == "research_only"
    assert report["profitability_claim"] is False
    assert report["scenario_selection"] == "none; all scenarios are reported"
    assert len(baseline["folds"]) == 2
    assert baseline["summary"]["fold_count"] == 2
    assert baseline["summary"]["windows_with_trades"] == 0
    assert baseline["summary"]["positive_window_fraction"] is None
    assert {item["name"] for item in report["cost_scenarios"]} == {
        "cost_1.5x",
        "cost_2x",
    }


def test_cli_walk_forward_rejects_gap_bars(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "validation.json"
    bars.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,2000,3000,100,100,100,100,1,2100,2100,1,raw_ticks\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "validate-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
            "--train-size",
            "1",
            "--validation-size",
            "1",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "rejects bars with gaps" in result.stderr
    assert not report_path.exists()


def test_cli_inspects_bar_file_and_reports_hash_and_gap_coverage(tmp_path) -> None:
    bars = tmp_path / "bars.csv"
    report_path = tmp_path / "audit.json"
    content = (
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,2000,3000,101,101,101,101,2,2100,2100,1,raw_ticks\n"
    )
    bars.write_text(content, encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "inspect-bars",
            str(bars),
            str(report_path),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    report = json.loads(report_path.read_text(encoding="utf-8"))
    audit = report["data_audit"]

    assert "bar data audit" in result.stdout
    assert report["status"] == "data_quality_audit"
    assert report["profitability_claim"] is False
    assert audit["sha256"] == hashlib.sha256(bars.read_bytes()).hexdigest()
    assert audit["bar_count"] == 2
    assert audit["observed_span_expected_bars"] == 3
    assert audit["observed_span_coverage_fraction"] == str(Decimal("2") / Decimal("3"))
    assert audit["missing_intervals"] == 1
    assert audit["maximum_ticks_per_bar"] == 2


def test_cli_inspect_bars_refuses_to_overwrite_existing_report(
    monkeypatch,
    tmp_path,
) -> None:
    source = tmp_path / "bars.csv"
    output = tmp_path / "audit.json"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n",
        encoding="utf-8",
    )
    output.write_text("existing report", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "inspect-bars",
            str(source),
            str(output),
            "--symbol",
            "TEST",
        ],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert output.read_text(encoding="utf-8") == "existing report"


def test_cli_fetch_deriv_ticks_writes_normalized_csv_without_network(
    monkeypatch,
    tmp_path,
) -> None:
    output = tmp_path / "ticks.csv"
    expected = (Tick("TEST", 1_000, Decimal("10.25"), 2_000),)

    async def fake_history(*args, **kwargs):
        assert args == (1234, "TEST")
        assert kwargs["count"] == 1
        return expected

    monkeypatch.setattr(cli, "get_tick_history", fake_history)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "fetch-deriv-ticks",
            str(output),
            "--symbol",
            "TEST",
            "--app-id",
            "1234",
            "--count",
            "1",
        ],
    )

    cli.main()

    assert load_ticks_csv(output) == expected


def test_cli_fetch_deriv_history_writes_all_requested_range_ticks(
    monkeypatch,
    tmp_path,
) -> None:
    output = tmp_path / "history.csv"
    expected = (
        Tick("TEST", 1_000, Decimal("10.25"), 2_000),
        Tick("TEST", 2_000, Decimal("10.5"), 2_000),
    )

    async def fake_history(*args, **kwargs):
        assert args == (1234, "TEST")
        assert kwargs["start_epoch_seconds"] == 1
        assert kwargs["end_epoch_seconds"] == 2
        assert kwargs["page_size"] == 10
        assert kwargs["max_pages"] == 5
        return expected

    monkeypatch.setattr(cli, "get_historical_ticks", fake_history)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "fetch-deriv-history",
            str(output),
            "--symbol",
            "TEST",
            "--app-id",
            "1234",
            "--start-epoch-seconds",
            "1",
            "--end-epoch-seconds",
            "2",
            "--page-size",
            "10",
            "--max-pages",
            "5",
        ],
    )

    cli.main()

    assert load_ticks_csv(output) == expected


def test_cli_fetch_deriv_ticks_refuses_to_overwrite_existing_file(
    monkeypatch,
    tmp_path,
) -> None:
    output = tmp_path / "ticks.csv"
    output.write_text("existing", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "fetch-deriv-ticks",
            str(output),
            "--symbol",
            "TEST",
        ],
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2
    assert output.read_text(encoding="utf-8") == "existing"


def test_cli_lists_symbols_from_public_api(monkeypatch, capsys) -> None:
    # An empty value blocks .env loading and selects the public path.
    monkeypatch.setenv("DERIV_TOKEN", "")

    async def fake_symbols(*args, **kwargs):
        assert args == (1234,)
        assert kwargs["search"] == "75"
        return (
            DerivSymbol(
                symbol="1HZ75V",
                display_name="Volatility 75 (1s) Index",
                market="synthetic_index",
                market_display_name="Derived",
                subgroup="synthetic_index",
                subgroup_display_name="Continuous Indices",
                exchange_is_open=True,
                is_trading_suspended=False,
                pip=Decimal("0.01"),
            ),
        )

    monkeypatch.setattr(cli, "get_active_symbols", fake_symbols)
    monkeypatch.setattr(
        sys,
        "argv",
        ["meanbb", "deriv-symbols", "--app-id", "1234", "--search", "75"],
    )

    cli.main()
    report = json.loads(capsys.readouterr().out)

    assert report["account_specific"] is False
    assert report["symbols"][0]["symbol"] == "1HZ75V"


def test_cli_lists_account_symbols_with_token(monkeypatch, capsys) -> None:
    async def fake_account_symbols(*args, **kwargs):
        assert args == (1234, "token-abc")
        assert kwargs["search"] == "75"
        return (
            DerivAccount(
                loginid="VRTC12345",
                is_virtual=1,
                currency="USD",
                balance=Decimal("10000"),
            ),
            (
                DerivSymbol(
                    symbol="1HZ75V",
                    display_name="Volatility 75 (1s) Index",
                    market="synthetic_index",
                    market_display_name="Derived",
                    subgroup="synthetic_index",
                    subgroup_display_name="Continuous Indices",
                    exchange_is_open=True,
                    is_trading_suspended=False,
                    pip=Decimal("0.01"),
                ),
            ),
        )

    monkeypatch.setattr(cli, "get_account_active_symbols", fake_account_symbols)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "deriv-symbols",
            "--app-id",
            "1234",
            "--search",
            "75",
            "--token",
            "token-abc",
        ],
    )

    cli.main()
    report = json.loads(capsys.readouterr().out)

    assert report["account_specific"] is True
    assert report["account"]["loginid"] == "VRTC12345"
    assert report["account"]["is_virtual"] == 1
    assert report["symbols"][0]["symbol"] == "1HZ75V"


def test_cli_writes_research_only_control_study(monkeypatch, tmp_path) -> None:
    from meanbb.research import ControlArm, ControlStudy, ShuffleNull

    source = tmp_path / "bars.csv"
    output = tmp_path / "controls.json"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,1000,2000,101,101,101,101,1,1100,1100,0,raw_ticks\n"
        "TEST,1000,2000,3000,102,102,102,102,1,2100,2100,0,raw_ticks\n",
        encoding="utf-8",
    )
    study = ControlStudy(
        symbol="TEST",
        bar_count=3,
        interval_ms=1_000,
        seed=0,
        gate_enabled=True,
        arms=(
            ControlArm(
                name="observed",
                trade_count=1,
                expectancy_points=Decimal("-0.5"),
                profit_factor=Decimal("0.75"),
                candidate_entry_bars=2,
                eligible_entry_bars=1,
            ),
        ),
        shuffle_null=ShuffleNull(
            shuffle_count=2,
            trade_count=2,
            expectancy_min_points=Decimal("-1"),
            expectancy_median_points=Decimal("0"),
            expectancy_max_points=Decimal("1"),
        ),
        observed_expectancy_percentile=Decimal("0.5"),
    )
    monkeypatch.setattr(cli, "run_control_study", lambda *args, **kwargs: study)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "control-suite",
            str(source),
            str(output),
            "--symbol",
            "TEST",
            "--shuffles",
            "2",
        ],
    )

    cli.main()
    report = json.loads(output.read_text(encoding="utf-8"))

    assert report["status"] == "research_only"
    assert report["profitability_claim"] is False
    assert report["bar_count"] == 3
    assert report["arms"][0]["name"] == "observed"
    assert report["arms"][0]["expectancy_points"] == "-0.5"
    assert report["shuffle_null"]["shuffle_count"] == 2
    assert report["observed_expectancy_percentile"] == "0.5"
    assert report["gate_enabled"] is True


def test_cli_control_suite_can_replay_without_the_gate(monkeypatch, tmp_path) -> None:
    from meanbb.research import ControlArm, ControlStudy, ShuffleNull

    source = tmp_path / "bars.csv"
    output = tmp_path / "controls.json"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,1000,2000,101,101,101,101,1,1100,1100,0,raw_ticks\n"
        "TEST,1000,2000,3000,102,102,102,102,1,2100,2100,0,raw_ticks\n",
        encoding="utf-8",
    )
    study = ControlStudy(
        symbol="TEST",
        bar_count=3,
        interval_ms=1_000,
        seed=0,
        gate_enabled=False,
        arms=(
            ControlArm(
                name="observed",
                trade_count=2,
                expectancy_points=Decimal("-0.25"),
                profit_factor=Decimal("0.9"),
                candidate_entry_bars=2,
                eligible_entry_bars=0,
            ),
        ),
        shuffle_null=ShuffleNull(
            shuffle_count=2,
            trade_count=2,
            expectancy_min_points=Decimal("-1"),
            expectancy_median_points=Decimal("0"),
            expectancy_max_points=Decimal("1"),
        ),
        observed_expectancy_percentile=Decimal("0.25"),
    )
    captured: dict[str, object] = {}

    def fake_study(*args, **kwargs):
        captured.update(kwargs)
        return study

    monkeypatch.setattr(cli, "run_control_study", fake_study)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "meanbb",
            "control-suite",
            str(source),
            str(output),
            "--symbol",
            "TEST",
            "--no-regime-gate",
            "--shuffles",
            "2",
        ],
    )

    cli.main()
    report = json.loads(output.read_text(encoding="utf-8"))

    assert captured["gate_enabled"] is False
    assert report["gate_enabled"] is False
    assert report["observed_expectancy_percentile"] == "0.25"
    assert any("not gate-filtered" in limit for limit in report["limits"])


def test_cli_control_suite_rejects_gap_bars(tmp_path) -> None:
    source = tmp_path / "bars.csv"
    output = tmp_path / "controls.json"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,100,100,100,100,1,100,100,0,raw_ticks\n"
        "TEST,1000,2000,3000,100,100,100,100,1,2100,2100,1,raw_ticks\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "meanbb",
            "control-suite",
            str(source),
            str(output),
            "--symbol",
            "TEST",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "rejects bars with gaps" in result.stderr
    assert not output.exists()


def test_cli_mean_reversion_gate_is_opt_in(tmp_path) -> None:
    source = tmp_path / "bars.csv"
    output = tmp_path / "report.json"
    header = (
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source"
    )
    lines = [header]
    for index in range(400):
        epoch_ms = index * 1_000
        price = Decimal(str(round(3000 + 10 * math.sin(index / 2.5), 2)))
        value = str(price)
        lines.append(
            f"1HZ75V,1000,{epoch_ms},{epoch_ms + 1000},{value},{value},{value},"
            f"{value},1,{epoch_ms},{epoch_ms},0,raw_ticks"
        )
    source.write_text("\n".join(lines) + "\n", encoding="utf-8")

    command = [
        sys.executable,
        "-m",
        "meanbb",
        "backtest-bars",
        str(source),
        str(output),
        "--symbol",
        "1HZ75V",
        "--period",
        "5",
        "--entry-z",
        "0.5",
    ]
    subprocess.run(command, check=True, text=True, capture_output=True)
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["regime_gate"] == {"enabled": False}

    output.unlink()
    subprocess.run(
        [
            *command,
            "--mean-reversion-gate",
            "--regime-window",
            "100",
            "--regime-max-lag",
            "2",
        ],
        check=True,
        text=True,
        capture_output=True,
    )
    report = json.loads(output.read_text(encoding="utf-8"))
    gate = report["regime_gate"]
    assert gate["enabled"] is True
    assert gate["candidate_entry_bars"] >= 1
    assert 0 <= gate["eligible_entry_bars"] <= gate["candidate_entry_bars"]
    assert gate["blocked_entry_bars"] == (
        gate["candidate_entry_bars"] - gate["eligible_entry_bars"]
    )
    assert set(gate["block_reason_counts"]) <= {
        "insufficient_history",
        "constant_price_window",
        "adf_unit_root_not_rejected",
        "ar1_not_mean_reverting",
        "half_life_outside_range",
    }
