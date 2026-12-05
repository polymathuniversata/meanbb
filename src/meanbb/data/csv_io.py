"""Strict CSV import for normalized ticks and export for closed bars."""

import csv
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path

from meanbb.data.bars import Bar, BarAggregator, Tick

_REQUIRED_TICK_COLUMNS = {
    "symbol",
    "epoch_ms",
    "quote",
    "receive_epoch_ms",
}
_OPTIONAL_TICK_COLUMNS = {"bid", "ask", "sequence"}
_TICK_COLUMNS = (
    "symbol",
    "epoch_ms",
    "quote",
    "receive_epoch_ms",
    "bid",
    "ask",
    "sequence",
)
_BAR_COLUMNS = (
    "symbol",
    "interval_ms",
    "open_epoch_ms",
    "close_epoch_ms",
    "open",
    "high",
    "low",
    "close",
    "tick_count",
    "first_tick_epoch_ms",
    "last_tick_epoch_ms",
    "gap_before_bars",
    "source",
)
_REQUIRED_BAR_COLUMNS = set(_BAR_COLUMNS)


def load_ticks_csv(path: str | Path) -> tuple[Tick, ...]:
    """Load normalized ticks from CSV, preserving file order and Decimal prices."""
    ticks: list[Tick] = []
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        if columns is None:
            raise ValueError("tick CSV is missing a header row")
        if len(columns) != len(set(columns)):
            raise ValueError("tick CSV header contains duplicate columns")
        column_set = set(columns)
        unknown = column_set - _REQUIRED_TICK_COLUMNS - _OPTIONAL_TICK_COLUMNS
        missing = _REQUIRED_TICK_COLUMNS - column_set
        if missing or unknown:
            details = []
            if missing:
                details.append(f"missing columns: {', '.join(sorted(missing))}")
            if unknown:
                details.append(f"unknown columns: {', '.join(sorted(unknown))}")
            raise ValueError("invalid tick CSV header (" + "; ".join(details) + ")")
        if ("bid" in column_set) != ("ask" in column_set):
            raise ValueError(
                "tick CSV must include both bid and ask columns or neither"
            )

        for line_number, row in enumerate(reader, start=2):
            if row.get("symbol") is None and all(
                value is None for value in row.values()
            ):
                continue
            if None in row:
                raise ValueError(f"line {line_number}: too many CSV fields")
            try:
                bid = _optional_decimal(row, "bid")
                ask = _optional_decimal(row, "ask")
                ticks.append(
                    Tick(
                        symbol=_required_text(row, "symbol"),
                        epoch_ms=_required_integer(row, "epoch_ms"),
                        quote=_required_decimal(row, "quote"),
                        receive_epoch_ms=_required_integer(row, "receive_epoch_ms"),
                        bid=bid,
                        ask=ask,
                        sequence=_optional_text(row, "sequence"),
                    )
                )
            except (InvalidOperation, ValueError) as error:
                raise ValueError(f"line {line_number}: {error}") from error
    if not ticks:
        raise ValueError("tick CSV contains no data rows")
    return tuple(ticks)


def aggregate_ticks(
    ticks: Iterable[Tick],
    *,
    symbol: str,
    interval_ms: int = 1_000,
) -> tuple[Bar, ...]:
    """Aggregate ordered ticks into immutable closed bars without filling gaps."""
    aggregator = BarAggregator(symbol=symbol, interval_ms=interval_ms)
    bars: list[Bar] = []
    last_tick: Tick | None = None
    for tick in ticks:
        completed = aggregator.add(tick)
        if completed is not None:
            bars.append(completed)
        last_tick = tick
    if last_tick is None:
        raise ValueError("at least one tick is required")
    final_bar = aggregator.close_due(
        (last_tick.epoch_ms // interval_ms + 1) * interval_ms
    )
    if final_bar is not None:
        bars.append(final_bar)
    return tuple(bars)


def write_ticks_csv(path: str | Path, ticks: Iterable[Tick]) -> int:
    """Write normalized ticks to a new CSV file and return the number written."""
    count = 0
    with Path(path).open("x", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=_TICK_COLUMNS)
        writer.writeheader()
        for tick in ticks:
            if not isinstance(tick, Tick):
                raise ValueError("only Tick values can be exported")
            writer.writerow(
                {
                    "symbol": tick.symbol,
                    "epoch_ms": tick.epoch_ms,
                    "quote": str(tick.quote),
                    "receive_epoch_ms": tick.receive_epoch_ms,
                    "bid": str(tick.bid) if tick.bid is not None else "",
                    "ask": str(tick.ask) if tick.ask is not None else "",
                    "sequence": tick.sequence if tick.sequence is not None else "",
                }
            )
            count += 1
    return count


def write_bars_csv(path: str | Path, bars: Iterable[Bar]) -> int:
    """Write closed bars to CSV and return the number written."""
    count = 0
    with Path(path).open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=_BAR_COLUMNS)
        writer.writeheader()
        for bar in bars:
            if not isinstance(bar, Bar) or not bar.is_closed:
                raise ValueError("only closed Bar values can be exported")
            writer.writerow(
                {
                    "symbol": bar.symbol,
                    "interval_ms": bar.interval_ms,
                    "open_epoch_ms": bar.open_epoch_ms,
                    "close_epoch_ms": bar.close_epoch_ms,
                    "open": str(bar.open),
                    "high": str(bar.high),
                    "low": str(bar.low),
                    "close": str(bar.close),
                    "tick_count": bar.tick_count,
                    "first_tick_epoch_ms": bar.first_tick_epoch_ms,
                    "last_tick_epoch_ms": bar.last_tick_epoch_ms,
                    "gap_before_bars": bar.gap_before_bars,
                    "source": bar.source,
                }
            )
            count += 1
    return count


def load_bars_csv(path: str | Path, *, symbol: str) -> tuple[Bar, ...]:
    """Load closed bars from the format emitted by :func:`write_bars_csv`."""
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must not be empty")
    bars: list[Bar] = []
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        if columns is None:
            raise ValueError("bar CSV is missing a header row")
        if len(columns) != len(set(columns)):
            raise ValueError("bar CSV header contains duplicate columns")
        missing = _REQUIRED_BAR_COLUMNS - set(columns)
        unknown = set(columns) - _REQUIRED_BAR_COLUMNS
        if missing or unknown:
            details = []
            if missing:
                details.append(f"missing columns: {', '.join(sorted(missing))}")
            if unknown:
                details.append(f"unknown columns: {', '.join(sorted(unknown))}")
            raise ValueError("invalid bar CSV header (" + "; ".join(details) + ")")

        previous: Bar | None = None
        for line_number, row in enumerate(reader, start=2):
            if row.get("symbol") is None and all(
                value is None for value in row.values()
            ):
                continue
            if None in row:
                raise ValueError(f"line {line_number}: too many CSV fields")
            try:
                bar = Bar(
                    symbol=_required_text(row, "symbol"),
                    interval_ms=_required_integer(row, "interval_ms"),
                    open_epoch_ms=_required_integer(row, "open_epoch_ms"),
                    close_epoch_ms=_required_integer(row, "close_epoch_ms"),
                    open=_required_decimal(row, "open"),
                    high=_required_decimal(row, "high"),
                    low=_required_decimal(row, "low"),
                    close=_required_decimal(row, "close"),
                    tick_count=_required_integer(row, "tick_count"),
                    first_tick_epoch_ms=_required_integer(row, "first_tick_epoch_ms"),
                    last_tick_epoch_ms=_required_integer(row, "last_tick_epoch_ms"),
                    gap_before_bars=_required_integer(row, "gap_before_bars"),
                    source=_required_text(row, "source"),
                )
                _validate_bar(bar, symbol.strip())
                if previous is None:
                    if bar.gap_before_bars != 0:
                        raise ValueError(
                            "first bar must have gap_before_bars equal to 0"
                        )
                else:
                    if bar.interval_ms != previous.interval_ms:
                        raise ValueError("all bars must use the same interval")
                    if bar.open_epoch_ms < previous.close_epoch_ms:
                        raise ValueError("bars must be strictly chronological")
                    expected_gap = (
                        bar.open_epoch_ms - previous.close_epoch_ms
                    ) // bar.interval_ms
                    if bar.gap_before_bars != expected_gap:
                        raise ValueError(
                            "gap_before_bars must match the missing interval count"
                        )
                bars.append(bar)
                previous = bar
            except (InvalidOperation, ValueError) as error:
                raise ValueError(f"line {line_number}: {error}") from error
    if not bars:
        raise ValueError("bar CSV contains no data rows")
    return tuple(bars)


def _required_text(row: dict[str, str | None], name: str) -> str:
    value = row.get(name)
    if value is None or not value.strip():
        raise ValueError(f"{name} must not be empty")
    return value.strip()


def _optional_text(row: dict[str, str | None], name: str) -> str | None:
    value = row.get(name)
    return value.strip() if value is not None and value.strip() else None


def _required_integer(row: dict[str, str | None], name: str) -> int:
    value = _required_text(row, name)
    try:
        return int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer") from error


def _required_decimal(row: dict[str, str | None], name: str) -> Decimal:
    value = _required_text(row, name)
    try:
        return Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"{name} must be a decimal") from error


def _optional_decimal(row: dict[str, str | None], name: str) -> Decimal | None:
    value = row.get(name)
    if value is None or not value.strip():
        return None
    try:
        return Decimal(value.strip())
    except InvalidOperation as error:
        raise ValueError(f"{name} must be a decimal") from error


def _validate_bar(bar: Bar, expected_symbol: str) -> None:
    if bar.symbol != expected_symbol:
        raise ValueError(
            f"expected symbol {expected_symbol!r}, received {bar.symbol!r}"
        )
    if bar.interval_ms <= 0 or bar.open_epoch_ms < 0:
        raise ValueError("bar interval must be positive and open time non-negative")
    if bar.close_epoch_ms != bar.open_epoch_ms + bar.interval_ms:
        raise ValueError("bar close time must equal open time plus interval")
    if bar.open_epoch_ms % bar.interval_ms != 0:
        raise ValueError("bar open time must align to its interval boundary")
    if bar.tick_count < 0 or (bar.tick_count == 0 and bar.source == "raw_ticks"):
        raise ValueError("tick_count must be positive for raw tick bars")
    if not bar.open_epoch_ms <= bar.first_tick_epoch_ms <= bar.last_tick_epoch_ms:
        raise ValueError("tick timestamps must be ordered within the bar")
    if bar.last_tick_epoch_ms >= bar.close_epoch_ms:
        raise ValueError("tick timestamps must be before the bar close")
    if bar.gap_before_bars < 0:
        raise ValueError("gap_before_bars must be non-negative")
    for name in ("open", "high", "low", "close"):
        price = getattr(bar, name)
        if not price.is_finite() or price <= 0:
            raise ValueError(f"{name} must be finite and positive")
    if bar.high < max(bar.open, bar.close, bar.low):
        raise ValueError("high must not be below OHLC values")
    if bar.low > min(bar.open, bar.close, bar.high):
        raise ValueError("low must not be above OHLC values")
