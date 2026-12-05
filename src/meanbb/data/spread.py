"""Spread statistics from normalized ticks carrying bid/ask."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from statistics import median

from meanbb.data import Tick


@dataclass(frozen=True, slots=True)
class SpreadStats:
    """Descriptive spread distribution in absolute instrument price units."""

    tick_count: int
    ticks_with_quotes: int
    min_spread: Decimal | None
    median_spread: Decimal | None
    mean_spread: Decimal | None
    p90_spread: Decimal | None
    max_spread: Decimal | None


def compute_spread_stats(ticks: tuple[Tick, ...] | list[Tick]) -> SpreadStats:
    """Summarize ask-bid spreads; ticks without both sides are excluded."""
    spreads: list[Decimal] = []
    for tick in ticks:
        if tick.bid is None or tick.ask is None:
            continue
        spread = tick.ask - tick.bid
        if spread < 0:
            raise ValueError("tick ask is below bid")
        spreads.append(spread)
    if not spreads:
        return SpreadStats(
            tick_count=len(ticks),
            ticks_with_quotes=0,
            min_spread=None,
            median_spread=None,
            mean_spread=None,
            p90_spread=None,
            max_spread=None,
        )
    ordered = sorted(spreads)
    p90_index = min(len(ordered) - 1, int(len(ordered) * 0.9))
    return SpreadStats(
        tick_count=len(ticks),
        ticks_with_quotes=len(spreads),
        min_spread=ordered[0],
        median_spread=Decimal(str(median(ordered))),
        mean_spread=sum(ordered) / len(ordered),
        p90_spread=ordered[p90_index],
        max_spread=ordered[-1],
    )
