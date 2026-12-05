"""Descriptive audit metrics for validated closed-bar sequences."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from meanbb.data.bars import Bar


@dataclass(frozen=True, slots=True)
class BarsAudit:
    """Coverage and basic structural diagnostics for one bar sequence."""

    bar_count: int
    symbol: str
    interval_ms: int
    first_open_epoch_ms: int
    last_close_epoch_ms: int
    expected_bars_in_span: int
    observed_bars_in_span: int
    coverage_fraction: Decimal
    missing_intervals: int
    maximum_gap_before_bars: int
    minimum_tick_count: int
    maximum_tick_count: int
    sources: tuple[str, ...]


def audit_bars(bars: Sequence[Bar]) -> BarsAudit:
    """Summarize the observed span without inferring data outside its endpoints."""
    if not bars:
        raise ValueError("at least one bar is required")
    if any(not isinstance(bar, Bar) or not bar.is_closed for bar in bars):
        raise ValueError("audit requires only closed Bar values")
    first = bars[0]
    missing_intervals = 0
    maximum_gap = 0
    sources: set[str] = set()
    tick_counts: list[int] = []
    previous: Bar | None = None
    for bar in bars:
        if bar.symbol != first.symbol:
            raise ValueError("all bars must use the same symbol")
        if bar.interval_ms != first.interval_ms:
            raise ValueError("all bars must use the same interval")
        if previous is not None:
            if bar.open_epoch_ms < previous.close_epoch_ms:
                raise ValueError("bars must be strictly chronological")
            actual_gap = (
                bar.open_epoch_ms - previous.close_epoch_ms
            ) // bar.interval_ms
            if bar.gap_before_bars != actual_gap:
                raise ValueError(
                    "gap_before_bars must match the missing interval count"
                )
        missing_intervals += bar.gap_before_bars
        maximum_gap = max(maximum_gap, bar.gap_before_bars)
        sources.add(bar.source)
        tick_counts.append(bar.tick_count)
        previous = bar

    expected_bars = (bars[-1].close_epoch_ms - first.open_epoch_ms) // first.interval_ms
    coverage = Decimal(len(bars)) / Decimal(expected_bars)
    return BarsAudit(
        bar_count=len(bars),
        symbol=first.symbol,
        interval_ms=first.interval_ms,
        first_open_epoch_ms=first.open_epoch_ms,
        last_close_epoch_ms=bars[-1].close_epoch_ms,
        expected_bars_in_span=expected_bars,
        observed_bars_in_span=len(bars),
        coverage_fraction=coverage,
        missing_intervals=missing_intervals,
        maximum_gap_before_bars=maximum_gap,
        minimum_tick_count=min(tick_counts),
        maximum_tick_count=max(tick_counts),
        sources=tuple(sorted(sources)),
    )
