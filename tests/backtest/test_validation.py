from dataclasses import replace
from decimal import Decimal

import pytest

from meanbb.backtest import (
    BacktestConfig,
    BacktestResult,
    CostModel,
    Fill,
    Trade,
    WalkForwardFold,
    WalkForwardRun,
    calculate_performance_metrics,
    create_robustness_scenarios,
    create_walk_forward_folds,
    evaluate_walk_forward,
    replay_bars,
    stress_cost_models,
    summarize_walk_forward_runs,
)
from meanbb.data import Bar
from meanbb.strategy import PositionSide


def bar(index: int, close: str) -> Bar:
    epoch_ms = index * 1_000
    price = Decimal(close)
    return Bar(
        symbol="TEST",
        interval_ms=1_000,
        open_epoch_ms=epoch_ms,
        close_epoch_ms=epoch_ms + 1_000,
        open=price,
        high=price,
        low=price,
        close=price,
        tick_count=1,
        first_tick_epoch_ms=epoch_ms,
        last_tick_epoch_ms=epoch_ms,
        gap_before_bars=0,
    )


def trade(net: str, index: int) -> Trade:
    price = Decimal("100")
    fill = Fill(epoch_ms=index, price=price, gross_cost_points=Decimal("0"))
    return Trade(
        side=PositionSide.LONG,
        entry=fill,
        exit=fill,
        reason="test",
        gross_profit_points=Decimal(net),
        net_profit_points=Decimal(net),
    )


def result(*outcomes: str) -> BacktestResult:
    trades = tuple(trade(outcome, index) for index, outcome in enumerate(outcomes))
    net = sum((item.net_profit_points for item in trades), Decimal("0"))
    gross = sum((item.gross_profit_points for item in trades), Decimal("0"))
    return BacktestResult(
        trades=trades,
        gross_profit_points=gross,
        net_profit_points=net,
        total_spread_points=Decimal("0"),
        total_slippage_points=Decimal("0"),
        total_commission_points=Decimal("0"),
        skipped_signals=0,
        unclosed_position_side=None,
        unclosed_entry_fill=None,
        pending_entry_side=None,
    )


def test_walk_forward_folds_are_chronological_purged_and_embargoed() -> None:
    folds = create_walk_forward_folds(
        observation_count=50,
        train_size=20,
        validation_size=10,
        step_size=10,
        purge_bars=2,
        embargo_bars=3,
    )

    assert folds == (
        WalkForwardFold(0, 18, 23, 33),
        WalkForwardFold(10, 28, 33, 43),
    )
    for fold in folds:
        assert fold.train_end <= fold.validation_start
        assert fold.validation_end <= 50


@pytest.mark.parametrize(
    "kwargs",
    [
        {"observation_count": -1, "train_size": 5, "validation_size": 2},
        {"observation_count": 10, "train_size": 0, "validation_size": 2},
        {
            "observation_count": 10,
            "train_size": 3,
            "validation_size": 2,
            "purge_bars": 3,
        },
        {
            "observation_count": 10,
            "train_size": 3,
            "validation_size": 2,
            "step_size": 0,
        },
    ],
)
def test_walk_forward_rejects_invalid_split_parameters(
    kwargs: dict[str, int],
) -> None:
    with pytest.raises(ValueError):
        create_walk_forward_folds(**kwargs)


def test_metrics_report_trade_outcomes_and_deterministic_bootstrap_interval() -> None:
    backtest = result("3", "-1", "2", "-2")
    first = calculate_performance_metrics(
        backtest, bootstrap_samples=500, random_seed=42
    )
    second = calculate_performance_metrics(
        backtest, bootstrap_samples=500, random_seed=42
    )

    assert first == second
    assert first.trade_count == 4
    assert first.win_rate == Decimal("0.5")
    assert first.expectancy_points == Decimal("0.5")
    assert first.median_net_points == Decimal("0.5")
    assert first.profit_factor == Decimal(5) / Decimal(3)
    assert first.max_drawdown_points == Decimal("2")
    assert first.trade_sharpe is not None
    assert first.bootstrap_expectancy_ci is not None
    assert first.bootstrap_expectancy_ci[0] <= Decimal("0.5")
    assert first.bootstrap_expectancy_ci[1] >= Decimal("0.5")


def test_metrics_are_explicit_when_no_completed_trades_exist() -> None:
    metrics = calculate_performance_metrics(result(), bootstrap_samples=10)

    assert metrics.trade_count == 0
    assert metrics.win_rate is None
    assert metrics.expectancy_points is None
    assert metrics.profit_factor is None
    assert metrics.bootstrap_expectancy_ci is None


def test_cost_stress_scales_costs_without_changing_strategy_parameters() -> None:
    config = BacktestConfig(
        cost_model=CostModel(
            spread_points=Decimal("2"),
            slippage_points=Decimal("1"),
            commission_points=Decimal("0.5"),
        )
    )
    variants = stress_cost_models(config)

    assert [factor for factor, _ in variants] == [
        Decimal("1"),
        Decimal("1.5"),
        Decimal("2"),
    ]
    assert variants[0][1] == config
    assert variants[1][1].cost_model.spread_points == Decimal("3.0")
    assert variants[2][1].cost_model.commission_points == Decimal("1.0")
    assert variants[2][1].entry_z_score == config.entry_z_score


def test_robustness_scenarios_change_one_factor_and_are_deterministic() -> None:
    config = BacktestConfig()
    scenarios = create_robustness_scenarios(config)
    assert scenarios == create_robustness_scenarios(config)
    assert scenarios[0].config is config
    names = [scenario.name for scenario in scenarios]

    assert names[0] == "baseline"
    assert len(names) == len(set(names))
    for scenario in scenarios[1:]:
        changed = [
            field
            for field in (
                "bollinger_period",
                "bollinger_multiplier",
                "entry_z_score",
                "stop_z_score",
                "bollinger_ddof",
                "entry_delay_ms",
            )
            if getattr(scenario.config, field) != getattr(config, field)
        ]
        assert len(changed) == 1 or set(changed) == {
            "entry_z_score",
            "stop_z_score",
        }
    assert (
        next(
            item for item in scenarios if item.name == "period_minus_10pct"
        ).config.bollinger_period
        == 18
    )
    assert (
        next(
            item for item in scenarios if item.name == "period_plus_10pct"
        ).config.bollinger_period
        == 22
    )
    assert (
        next(
            item for item in scenarios if item.name == "alternate_standard_deviation"
        ).config.bollinger_ddof
        == 1
    )


def test_robustness_scenarios_omit_duplicate_period_and_delay_values() -> None:
    config = BacktestConfig(bollinger_period=2, entry_delay_ms=1_000)
    scenarios = create_robustness_scenarios(config)

    names = {item.name for item in scenarios}
    assert "period_minus_10pct" not in names
    assert "period_plus_10pct" not in names
    assert "entry_delay_1000ms" not in names


def test_walk_forward_summary_counts_no_trade_and_incomplete_windows() -> None:
    open_result = replace(
        result(),
        unclosed_position_side=PositionSide.LONG,
        unclosed_entry_fill=Fill(
            epoch_ms=1_000,
            price=Decimal("100"),
            gross_cost_points=Decimal("0"),
        ),
    )
    run = WalkForwardRun(
        fold=WalkForwardFold(0, 3, 3, 5),
        result=open_result,
        metrics=calculate_performance_metrics(open_result, bootstrap_samples=0),
    )
    summary = summarize_walk_forward_runs([run])

    assert summary.fold_count == 1
    assert summary.windows_with_trades == 0
    assert summary.positive_window_fraction is None
    assert summary.incomplete_windows == 1


def test_walk_forward_summary_calculates_positive_fraction_and_incomplete_count() -> (
    None
):
    first = result("2", "-1")
    second = result("-3")
    first_fold = WalkForwardFold(0, 5, 5, 10)
    second_fold = WalkForwardFold(5, 10, 10, 15)
    runs = [
        WalkForwardRun(
            fold=first_fold,
            result=first,
            metrics=calculate_performance_metrics(first, bootstrap_samples=0),
        ),
        WalkForwardRun(
            fold=second_fold,
            result=second,
            metrics=calculate_performance_metrics(second, bootstrap_samples=0),
        ),
    ]
    summary = summarize_walk_forward_runs(runs)

    assert summary.fold_count == 2
    assert summary.windows_with_trades == 2
    assert summary.positive_windows == 1
    assert summary.positive_window_fraction == Decimal("0.5")
    assert summary.median_net_profit_points == Decimal("-1")
    assert summary.worst_net_profit_points == Decimal("-3")


def test_cost_stress_runs_reduce_net_results_for_same_trade_path() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.extend(
        [
            bar(19, "101"),
            bar(20, "90"),
            bar(21, "91"),
            bar(22, "100"),
            bar(23, "100"),
        ]
    )
    base = BacktestConfig(
        bollinger_period=20,
        entry_delay_ms=1_000,
        cost_model=CostModel(
            spread_points=Decimal("1"),
            slippage_points=Decimal("0.5"),
            commission_points=Decimal("0.25"),
        ),
    )
    results = [
        replay_bars(
            bars,
            [True] * len(bars),
            stressed_config,
        )
        for _, stressed_config in stress_cost_models(base)
    ]

    assert all(len(item.trades) == 1 for item in results)
    assert (
        results[0].net_profit_points
        > results[1].net_profit_points
        > results[2].net_profit_points
    )


def test_walk_forward_replay_only_enters_on_or_after_validation_start() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.extend([bar(19, "101"), bar(20, "90"), bar(21, "91"), bar(22, "100")])
    runs = evaluate_walk_forward(
        bars,
        BacktestConfig(bollinger_period=20, entry_delay_ms=1_000),
        train_size=19,
        validation_size=4,
        regime_eligible=[True] * len(bars),
    )

    assert len(runs) == 1
    validation_start_epoch_ms = bars[runs[0].fold.validation_start].close_epoch_ms
    for item in runs[0].result.trades:
        assert item.entry.epoch_ms >= validation_start_epoch_ms


def test_training_signal_does_not_create_validation_entry() -> None:
    bars = [bar(index, "100") for index in range(20)]
    bars.extend([bar(20, "101"), bar(21, "100"), bar(22, "100"), bar(23, "100")])
    runs = evaluate_walk_forward(
        bars,
        BacktestConfig(bollinger_period=20),
        train_size=21,
        validation_size=3,
        regime_eligible=[True] * len(bars),
    )

    assert len(runs) == 1
    assert not runs[0].result.trades
    assert runs[0].result.unclosed_position_side is None
    assert runs[0].result.pending_entry_side is None


def test_walk_forward_requires_at_least_one_complete_fold() -> None:
    with pytest.raises(ValueError, match="not enough observations"):
        evaluate_walk_forward(
            [bar(0, "100")],
            BacktestConfig(bollinger_period=2),
            train_size=10,
            validation_size=5,
        )


def test_replay_reports_open_positions_instead_of_silently_discarding_them() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.extend([bar(19, "101"), bar(20, "90"), bar(21, "91")])
    backtest = replay_bars(
        bars,
        [True] * len(bars),
        BacktestConfig(bollinger_period=20),
    )

    assert not backtest.trades
    assert backtest.unclosed_position_side is PositionSide.LONG
    assert backtest.unclosed_entry_fill is not None
    assert backtest.pending_entry_side is None
