"""Decimal-safe tick validation and closed-bar aggregation."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal


class DuplicateTickError(ValueError):
    """Raised when an already observed tick is received again."""


class OutOfOrderTickError(ValueError):
    """Raised when a tick would revise a prior or already closed bar."""


class SymbolMismatchError(ValueError):
    """Raised when a tick does not match the aggregator's instrument."""


@dataclass(frozen=True, slots=True)
class Tick:
    """A normalized provider tick with UTC epoch-millisecond timestamps."""

    symbol: str
    epoch_ms: int
    quote: Decimal
    receive_epoch_ms: int
    bid: Decimal | None = None
    ask: Decimal | None = None
    sequence: str | int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must not be empty")
        for name, value in (
            ("epoch_ms", self.epoch_ms),
            ("receive_epoch_ms", self.receive_epoch_ms),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.receive_epoch_ms < self.epoch_ms:
            raise ValueError("receive_epoch_ms must not precede epoch_ms")
        _validate_price("quote", self.quote)
        if (self.bid is None) != (self.ask is None):
            raise ValueError("bid and ask must either both be provided or both omitted")
        if self.bid is not None and self.ask is not None:
            _validate_price("bid", self.bid)
            _validate_price("ask", self.ask)
            if self.bid > self.ask:
                raise ValueError("bid must not exceed ask")
        if self.sequence is not None and (
            isinstance(self.sequence, bool) or not isinstance(self.sequence, (str, int))
        ):
            raise ValueError("sequence must be a string, integer, or None")


@dataclass(frozen=True, slots=True)
class Bar:
    """An immutable, closed OHLC bar built from raw ticks."""

    symbol: str
    interval_ms: int
    open_epoch_ms: int
    close_epoch_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_count: int
    first_tick_epoch_ms: int
    last_tick_epoch_ms: int
    gap_before_bars: int
    is_closed: bool = True
    source: str = "raw_ticks"


@dataclass(frozen=True, slots=True)
class DataQualityStatus:
    """Current stream freshness and most recently observed gap status."""

    healthy: bool
    reasons: tuple[str, ...]
    tick_age_ms: int | None
    last_gap_before_bars: int


@dataclass(slots=True)
class _MutableBar:
    start_epoch_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_count: int
    first_tick_epoch_ms: int
    last_tick_epoch_ms: int
    gap_before_bars: int

    @classmethod
    def from_tick(
        cls, tick: Tick, start_epoch_ms: int, gap_before_bars: int
    ) -> _MutableBar:
        return cls(
            start_epoch_ms=start_epoch_ms,
            open=tick.quote,
            high=tick.quote,
            low=tick.quote,
            close=tick.quote,
            tick_count=1,
            first_tick_epoch_ms=tick.epoch_ms,
            last_tick_epoch_ms=tick.epoch_ms,
            gap_before_bars=gap_before_bars,
        )

    def add(self, tick: Tick) -> None:
        self.high = max(self.high, tick.quote)
        self.low = min(self.low, tick.quote)
        self.close = tick.quote
        self.tick_count += 1
        self.last_tick_epoch_ms = tick.epoch_ms


class BarAggregator:
    """Aggregate ordered ticks into fixed UTC bars without filling gaps."""

    def __init__(
        self,
        symbol: str,
        interval_ms: int = 1_000,
        stale_after_ms: int = 5_000,
        max_gap_bars: int = 5,
    ) -> None:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol must not be empty")
        _validate_integer("interval_ms", interval_ms, minimum=1)
        _validate_integer("stale_after_ms", stale_after_ms, minimum=0)
        _validate_integer("max_gap_bars", max_gap_bars, minimum=0)
        self.symbol = symbol
        self.interval_ms = interval_ms
        self.stale_after_ms = stale_after_ms
        self.max_gap_bars = max_gap_bars
        self._current: _MutableBar | None = None
        self._last_tick: Tick | None = None
        self._same_epoch_keys: set[tuple[object, ...]] = set()
        self._closed_through_epoch_ms = 0
        self._last_gap_before_bars = 0

    def add(self, tick: Tick) -> Bar | None:
        """Accept one tick; return the prior bar only once it is closed.

        Ticks must be supplied in nondecreasing event-time order. Equal-time
        ticks with distinct quotes/sequences are kept in arrival order.
        """
        if tick.symbol != self.symbol:
            raise SymbolMismatchError(
                f"expected symbol {self.symbol!r}, received {tick.symbol!r}"
            )
        if self._last_tick is not None and tick.epoch_ms < self._last_tick.epoch_ms:
            raise OutOfOrderTickError("tick event time moved backwards")

        if tick.epoch_ms < self._closed_through_epoch_ms:
            raise OutOfOrderTickError("tick belongs to an already closed bar")

        tick_key = self._deduplication_key(tick)
        if self._last_tick is None or tick.epoch_ms > self._last_tick.epoch_ms:
            self._same_epoch_keys = {tick_key}
        elif tick_key in self._same_epoch_keys:
            raise DuplicateTickError("duplicate tick at the same event time")
        else:
            self._same_epoch_keys.add(tick_key)

        bucket_start = tick.epoch_ms // self.interval_ms * self.interval_ms
        completed: Bar | None = None
        if self._current is None:
            if bucket_start < self._closed_through_epoch_ms:
                raise OutOfOrderTickError("tick belongs to an already closed bar")
            self._current = _MutableBar.from_tick(tick, bucket_start, 0)
        elif bucket_start == self._current.start_epoch_ms:
            self._current.add(tick)
        elif bucket_start > self._current.start_epoch_ms:
            completed = self._close_current()
            gap_before_bars = (
                bucket_start - completed.open_epoch_ms
            ) // self.interval_ms - 1
            self._last_gap_before_bars = gap_before_bars
            self._current = _MutableBar.from_tick(
                tick,
                bucket_start,
                gap_before_bars,
            )
        else:
            raise OutOfOrderTickError("tick would revise an earlier bar")

        self._last_tick = tick
        return completed

    def close_due(self, now_epoch_ms: int) -> Bar | None:
        """Close the current bar if its UTC interval has elapsed."""
        _validate_integer("now_epoch_ms", now_epoch_ms, minimum=0)
        if self._current is None:
            return None
        close_epoch_ms = self._current.start_epoch_ms + self.interval_ms
        if now_epoch_ms < close_epoch_ms:
            return None
        return self._close_current()

    def quality(self, now_epoch_ms: int) -> DataQualityStatus:
        """Return stream freshness and recent gap status for entry gating."""
        _validate_integer("now_epoch_ms", now_epoch_ms, minimum=0)

        reasons: list[str] = []
        if self._last_tick is None:
            tick_age_ms = None
            reasons.append("no_ticks_received")
        else:
            tick_age_ms = now_epoch_ms - self._last_tick.receive_epoch_ms
            if tick_age_ms < 0:
                reasons.append("local_clock_before_last_receipt")
            elif tick_age_ms > self.stale_after_ms:
                reasons.append("stale_tick_stream")
        if self._last_gap_before_bars > self.max_gap_bars:
            reasons.append("bar_gap_exceeded")
        return DataQualityStatus(
            healthy=not reasons,
            reasons=tuple(reasons),
            tick_age_ms=tick_age_ms,
            last_gap_before_bars=self._last_gap_before_bars,
        )

    def _close_current(self) -> Bar:
        current = self._current
        if current is None:
            raise RuntimeError("no open bar to close")
        close_epoch_ms = current.start_epoch_ms + self.interval_ms
        bar = Bar(
            symbol=self.symbol,
            interval_ms=self.interval_ms,
            open_epoch_ms=current.start_epoch_ms,
            close_epoch_ms=close_epoch_ms,
            open=current.open,
            high=current.high,
            low=current.low,
            close=current.close,
            tick_count=current.tick_count,
            first_tick_epoch_ms=current.first_tick_epoch_ms,
            last_tick_epoch_ms=current.last_tick_epoch_ms,
            gap_before_bars=current.gap_before_bars,
        )
        self._current = None
        self._closed_through_epoch_ms = close_epoch_ms
        return bar

    @staticmethod
    def _deduplication_key(tick: Tick) -> tuple[object, ...]:
        if tick.sequence is not None:
            return (tick.sequence,)
        return (tick.quote,)


FORWARD_FILL_SOURCE = "forward_fill"


def fill_bar_gaps(bars: Sequence[Bar]) -> tuple[Bar, ...]:
    """Insert synthetic flat bars for missing intervals.

    Each missing bucket becomes a bar whose OHLC equals the last observed
    close, ``tick_count`` 0, and ``source`` ``forward_fill``. Real bars that
    followed a gap have ``gap_before_bars`` reset to 0 because the interval
    is now covered; provenance is preserved through the fill bars' source
    label. The input must be nondecreasing, same-symbol, same-interval,
    closed bars.
    """
    if not bars:
        return ()
    first = bars[0]
    symbol = first.symbol
    interval_ms = first.interval_ms
    filled: list[Bar] = []
    previous_close_epoch_ms: int | None = None
    previous_close_price: Decimal | None = None
    previous_bar: Bar | None = None
    for bar in bars:
        if not isinstance(bar, Bar) or not bar.is_closed:
            raise ValueError("every bar must be an immutable closed Bar")
        if bar.symbol != symbol or bar.interval_ms != interval_ms:
            raise ValueError("all bars must share the same symbol and interval")
        if previous_bar is not None and bar.open_epoch_ms < previous_bar.close_epoch_ms:
            raise ValueError("bars must be strictly chronological")
        if previous_close_epoch_ms is None:
            missing_buckets = 0
        else:
            elapsed = bar.open_epoch_ms - previous_close_epoch_ms
            if elapsed < 0 or elapsed % interval_ms != 0:
                raise ValueError("bars overlap or are not interval-aligned")
            missing_buckets = elapsed // interval_ms
        fill_open = (
            previous_close_epoch_ms
            if previous_close_epoch_ms is not None
            else bar.open_epoch_ms
        )
        fill_price = (
            previous_close_price if previous_close_price is not None else bar.open
        )
        for _ in range(missing_buckets):
            fill_close = fill_open + interval_ms
            filled.append(
                Bar(
                    symbol=symbol,
                    interval_ms=interval_ms,
                    open_epoch_ms=fill_open,
                    close_epoch_ms=fill_close,
                    open=fill_price,
                    high=fill_price,
                    low=fill_price,
                    close=fill_price,
                    tick_count=0,
                    first_tick_epoch_ms=fill_open,
                    last_tick_epoch_ms=fill_open,
                    gap_before_bars=0,
                    source=FORWARD_FILL_SOURCE,
                )
            )
            fill_open = fill_close
        if bar.gap_before_bars != 0:
            bar = replace(bar, gap_before_bars=0)
        filled.append(bar)
        previous_bar = bar
        previous_close_epoch_ms = bar.close_epoch_ms
        previous_close_price = bar.close
    return tuple(filled)


def _validate_price(name: str, price: Decimal) -> None:
    if not isinstance(price, Decimal):
        raise ValueError(f"{name} must be Decimal")
    if not price.is_finite() or price <= 0:
        raise ValueError(f"{name} must be finite and positive")


def _validate_integer(name: str, value: int, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(
            f"{name} must be an integer greater than or equal to {minimum}"
        )
