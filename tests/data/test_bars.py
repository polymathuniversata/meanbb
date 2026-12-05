from decimal import Decimal

import pytest

from meanbb.data import (
    Bar,
    BarAggregator,
    DuplicateTickError,
    OutOfOrderTickError,
    SymbolMismatchError,
    Tick,
)


def make_tick(
    epoch_ms: int,
    quote: str,
    *,
    receive_epoch_ms: int | None = None,
    symbol: str = "TEST",
    sequence: str | int | None = None,
) -> Tick:
    return Tick(
        symbol=symbol,
        epoch_ms=epoch_ms,
        quote=Decimal(quote),
        receive_epoch_ms=(epoch_ms if receive_epoch_ms is None else receive_epoch_ms),
        sequence=sequence,
    )


def test_aggregates_ticks_and_closes_on_next_bucket() -> None:
    aggregator = BarAggregator("TEST")

    assert aggregator.add(make_tick(100, "10.0")) is None
    assert aggregator.add(make_tick(500, "12.0")) is None
    bar = aggregator.add(make_tick(1_000, "11.0"))

    assert bar is not None
    assert bar.open_epoch_ms == 0
    assert bar.close_epoch_ms == 1_000
    assert bar.open == Decimal("10.0")
    assert bar.high == Decimal("12.0")
    assert bar.low == Decimal("10.0")
    assert bar.close == Decimal("12.0")
    assert bar.tick_count == 2
    assert bar.first_tick_epoch_ms == 100
    assert bar.last_tick_epoch_ms == 500
    assert bar.is_closed


def test_close_due_closes_exact_boundary_and_rejects_late_tick() -> None:
    aggregator = BarAggregator("TEST")
    aggregator.add(make_tick(100, "10"))

    assert aggregator.close_due(999) is None
    bar = aggregator.close_due(1_000)

    assert bar is not None
    assert bar.close_epoch_ms == 1_000
    with pytest.raises(OutOfOrderTickError):
        aggregator.add(make_tick(999, "11"))


def test_gap_is_recorded_without_synthetic_empty_bars() -> None:
    aggregator = BarAggregator("TEST", max_gap_bars=2)
    aggregator.add(make_tick(100, "10"))

    first = aggregator.add(make_tick(4_100, "11"))
    assert first is not None
    assert first.gap_before_bars == 0
    assert aggregator.quality(4_100).last_gap_before_bars == 3
    assert "bar_gap_exceeded" in aggregator.quality(4_100).reasons

    aggregator.add(make_tick(5_100, "12"))
    assert aggregator.quality(5_100).healthy
    assert aggregator.quality(5_100).last_gap_before_bars == 0


def test_quality_reports_no_ticks_and_stale_stream() -> None:
    aggregator = BarAggregator("TEST", stale_after_ms=5_000)
    assert aggregator.quality(0).reasons == ("no_ticks_received",)

    aggregator.add(make_tick(100, "10", receive_epoch_ms=110))
    assert aggregator.quality(5_110).healthy
    assert aggregator.quality(5_111).reasons == ("stale_tick_stream",)


def test_duplicate_ticks_are_rejected_but_distinct_same_time_ticks_are_kept() -> None:
    aggregator = BarAggregator("TEST")
    aggregator.add(make_tick(100, "10"))

    with pytest.raises(DuplicateTickError):
        aggregator.add(make_tick(100, "10"))

    assert aggregator.add(make_tick(100, "11")) is None
    bar = aggregator.close_due(1_000)
    assert bar is not None
    assert bar.tick_count == 2
    assert bar.close == Decimal("11")


def test_explicit_sequence_allows_identical_quotes_at_same_timestamp() -> None:
    aggregator = BarAggregator("TEST")
    aggregator.add(make_tick(100, "10", sequence="tick-1"))
    assert aggregator.add(make_tick(100, "10", sequence="tick-2")) is None
    bar = aggregator.close_due(1_000)
    assert bar is not None
    assert bar.tick_count == 2


def test_out_of_order_and_wrong_symbol_ticks_are_rejected() -> None:
    aggregator = BarAggregator("TEST")
    aggregator.add(make_tick(500, "10"))

    with pytest.raises(OutOfOrderTickError):
        aggregator.add(make_tick(499, "11"))
    with pytest.raises(SymbolMismatchError):
        aggregator.add(make_tick(600, "11", symbol="OTHER"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"quote": Decimal("0")},
        {"quote": Decimal("-1")},
        {"quote": Decimal("NaN")},
        {"quote": 1.0},
        {"bid": Decimal("2"), "ask": Decimal("1")},
        {"bid": Decimal("1")},
    ],
)
def test_tick_rejects_invalid_quotes(kwargs: dict[str, object]) -> None:
    values: dict[str, object] = {
        "symbol": "TEST",
        "epoch_ms": 100,
        "quote": Decimal("10"),
        "receive_epoch_ms": 100,
    }
    values.update(kwargs)

    with pytest.raises(ValueError):
        Tick(**values)  # type: ignore[arg-type]


def test_gap_beyond_threshold_marks_the_new_bar() -> None:
    aggregator = BarAggregator("TEST")
    aggregator.add(make_tick(100, "10"))
    aggregator.add(make_tick(7_100, "12"))
    new_bar = aggregator.close_due(8_000)

    assert new_bar is not None
    assert new_bar.gap_before_bars == 6


def make_bar(
    open_epoch_ms: int,
    close: str,
    *,
    interval_ms: int = 1_000,
    gap_before_bars: int = 0,
    source: str = "raw_ticks",
    tick_count: int = 1,
) -> Bar:
    return Bar(
        symbol="TEST",
        interval_ms=interval_ms,
        open_epoch_ms=open_epoch_ms,
        close_epoch_ms=open_epoch_ms + interval_ms,
        open=Decimal(close),
        high=Decimal(close),
        low=Decimal(close),
        close=Decimal(close),
        tick_count=tick_count,
        first_tick_epoch_ms=open_epoch_ms,
        last_tick_epoch_ms=open_epoch_ms,
        gap_before_bars=gap_before_bars,
        source=source,
    )


def test_fill_bar_gaps_inserts_flat_marked_bars() -> None:
    from meanbb.data import fill_bar_gaps

    bars = (
        make_bar(0, "10.0"),
        make_bar(3_000, "11.0", gap_before_bars=2),
        make_bar(4_000, "12.0"),
    )

    filled = fill_bar_gaps(bars)

    assert len(filled) == 5
    assert [bar.open_epoch_ms for bar in filled] == [0, 1000, 2000, 3000, 4000]
    fills = [bar for bar in filled if bar.source == "forward_fill"]
    assert len(fills) == 2
    assert all(bar.close == Decimal("10.0") for bar in fills)
    assert all(bar.tick_count == 0 for bar in fills)
    assert all(bar.gap_before_bars == 0 for bar in filled)
    assert filled[3].close == Decimal("11.0")


def test_fill_bar_gaps_without_gaps_is_identity() -> None:
    from meanbb.data import fill_bar_gaps

    bars = (make_bar(0, "10.0"), make_bar(1_000, "11.0"))
    filled = fill_bar_gaps(bars)

    assert filled == bars


def test_fill_bar_gaps_rejects_overlap() -> None:
    from meanbb.data import fill_bar_gaps

    bars = (
        make_bar(0, "10.0"),
        make_bar(1_500, "11.0", interval_ms=1_000),
    )
    # second bar opens mid-interval relative to the first close
    with pytest.raises(ValueError, match="interval-aligned"):
        fill_bar_gaps(bars)
