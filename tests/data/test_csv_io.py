import csv
from dataclasses import replace
from decimal import Decimal

import pytest

from meanbb.data import (
    aggregate_ticks,
    audit_bars,
    load_bars_csv,
    load_ticks_csv,
    write_bars_csv,
)

TICK_HEADER = "symbol,epoch_ms,quote,receive_epoch_ms\n"


def test_load_ticks_preserves_decimal_precision_and_optional_fields(tmp_path) -> None:
    source = tmp_path / "ticks.csv"
    source.write_text(
        "symbol,epoch_ms,quote,receive_epoch_ms,bid,ask,sequence\n"
        "TEST,10,1.000000000000000001,12,1.0,1.1,tick-1\n",
        encoding="utf-8",
    )

    ticks = load_ticks_csv(source)

    assert ticks[0].quote == Decimal("1.000000000000000001")
    assert ticks[0].bid == Decimal("1.0")
    assert ticks[0].ask == Decimal("1.1")
    assert ticks[0].sequence == "tick-1"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "missing a header"),
        ("symbol,epoch_ms,quote\n", "missing columns"),
        (TICK_HEADER + "TEST,not-an-int,1,1\n", "line 2: epoch_ms must be an integer"),
        (TICK_HEADER + "TEST,0,NaN,0\n", "line 2: quote must be finite and positive"),
        (
            "symbol,epoch_ms,quote,receive_epoch_ms,bid\nTEST,0,1,0,1\n",
            "both bid and ask",
        ),
    ],
)
def test_load_ticks_rejects_malformed_csv(tmp_path, content, message) -> None:
    source = tmp_path / "bad.csv"
    source.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_ticks_csv(source)


def test_aggregate_ticks_and_export_closed_bars(tmp_path) -> None:
    source = tmp_path / "ticks.csv"
    source.write_text(
        TICK_HEADER
        + "TEST,100,10.1,100\n"
        + "TEST,900,10.8,900\n"
        + "TEST,1000,11.2,1000\n",
        encoding="utf-8",
    )
    destination = tmp_path / "bars.csv"
    bars = aggregate_ticks(load_ticks_csv(source), symbol="TEST")

    assert len(bars) == 2
    assert (bars[0].open, bars[0].high, bars[0].low, bars[0].close) == (
        Decimal("10.1"),
        Decimal("10.8"),
        Decimal("10.1"),
        Decimal("10.8"),
    )
    assert write_bars_csv(destination, bars) == 2
    with destination.open(encoding="utf-8", newline="") as output:
        rows = list(csv.DictReader(output))
    assert rows[0]["close_epoch_ms"] == "1000"
    assert rows[0]["source"] == "raw_ticks"
    assert rows[1]["open"] == "11.2"


def test_aggregate_ticks_rejects_out_of_order_ticks() -> None:
    from meanbb.data import Tick

    ticks = (
        Tick("TEST", 1_000, Decimal("1"), 1_000),
        Tick("TEST", 0, Decimal("1"), 1_000),
    )

    with pytest.raises(ValueError, match="event time moved backwards"):
        aggregate_ticks(ticks, symbol="TEST")


def test_load_bars_round_trips_exported_bars(tmp_path) -> None:
    tick_source = tmp_path / "ticks.csv"
    tick_source.write_text(
        TICK_HEADER + "TEST,100,10.1,100\nTEST,1100,10.2,1100\n",
        encoding="utf-8",
    )
    bars_path = tmp_path / "bars.csv"
    expected = aggregate_ticks(load_ticks_csv(tick_source), symbol="TEST")
    write_bars_csv(bars_path, expected)

    assert load_bars_csv(bars_path, symbol="TEST") == expected


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("OTHER,1000,0,1000,10,10,10,10,1,100,100,0,raw_ticks", "expected symbol"),
        ("TEST,1000,0,1000,10,9,10,10,1,100,100,0,raw_ticks", "high"),
        ("TEST,1000,0,1001,10,10,10,10,1,100,100,0,raw_ticks", "close time"),
    ],
)
def test_load_bars_rejects_invalid_values(tmp_path, row, message) -> None:
    source = tmp_path / "bars.csv"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        + row
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=message):
        load_bars_csv(source, symbol="TEST")


def test_load_bars_rejects_gap_count_that_does_not_match_timestamps(tmp_path) -> None:
    source = tmp_path / "bars.csv"
    source.write_text(
        "symbol,interval_ms,open_epoch_ms,close_epoch_ms,open,high,low,close,"
        "tick_count,first_tick_epoch_ms,last_tick_epoch_ms,gap_before_bars,source\n"
        "TEST,1000,0,1000,10,10,10,10,1,100,100,0,raw_ticks\n"
        "TEST,1000,2000,3000,10,10,10,10,1,2100,2100,0,raw_ticks\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing interval count"):
        load_bars_csv(source, symbol="TEST")


def test_audit_bars_reports_gaps_and_observed_span_coverage(tmp_path) -> None:
    tick_source = tmp_path / "ticks.csv"
    tick_source.write_text(
        TICK_HEADER + "TEST,100,10,100\nTEST,2100,11,2100\n",
        encoding="utf-8",
    )
    bars = aggregate_ticks(load_ticks_csv(tick_source), symbol="TEST")

    audit = audit_bars(bars)

    assert audit.bar_count == 2
    assert audit.expected_bars_in_span == 3
    assert audit.observed_bars_in_span == 2
    assert audit.coverage_fraction == Decimal(2) / Decimal(3)
    assert audit.missing_intervals == 1
    assert audit.maximum_gap_before_bars == 1
    assert audit.minimum_tick_count == audit.maximum_tick_count == 1
    assert audit.sources == ("raw_ticks",)


def test_audit_bars_rejects_gap_count_inconsistent_with_timestamps(tmp_path) -> None:
    source = tmp_path / "ticks.csv"
    source.write_text(
        TICK_HEADER + "TEST,100,10,100\nTEST,2100,11,2100\n",
        encoding="utf-8",
    )
    bars = list(aggregate_ticks(load_ticks_csv(source), symbol="TEST"))
    bars[1] = replace(bars[1], gap_before_bars=0)

    with pytest.raises(ValueError, match="gap_before_bars"):
        audit_bars(bars)


def test_compute_spread_stats_basic() -> None:
    from decimal import Decimal

    from meanbb.data import Tick, compute_spread_stats

    def tick(bid: str, ask: str) -> Tick:
        return Tick(
            symbol="T",
            epoch_ms=1,
            quote=Decimal("1"),
            receive_epoch_ms=1,
            bid=Decimal(bid),
            ask=Decimal(ask),
        )

    stats = compute_spread_stats(
        [tick("1.00", "1.02"), tick("1.00", "1.04"), tick("1.00", "1.06")]
    )

    assert stats.ticks_with_quotes == 3
    assert stats.min_spread == Decimal("0.02")
    assert stats.median_spread == Decimal("0.04")
    assert stats.max_spread == Decimal("0.06")


def test_compute_spread_stats_without_quotes() -> None:
    from decimal import Decimal

    from meanbb.data import Tick, compute_spread_stats

    ticks = [Tick(symbol="T", epoch_ms=1, quote=Decimal("1"), receive_epoch_ms=1)]
    stats = compute_spread_stats(ticks)

    assert stats.ticks_with_quotes == 0
    assert stats.median_spread is None
