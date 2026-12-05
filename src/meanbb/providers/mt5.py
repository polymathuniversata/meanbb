"""Read-only historical market data from a local MetaTrader 5 terminal.

Requires the MetaTrader5 Python package and a running, logged-in terminal.
The terminal must offer the requested symbol; this module never places,
modifies, or cancels orders.
"""

from __future__ import annotations

import math
import numbers
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from time import time_ns
from typing import Any

from meanbb.data import Tick

try:  # MetaTrader5 is only installable on Windows.
    import MetaTrader5 as _mt5
except ImportError:  # pragma: no cover - exercised on non-Windows hosts
    _mt5 = None

_MAX_EPOCH_SECONDS = 9_999_999_999


class Mt5Error(RuntimeError):
    """Raised when a MetaTrader 5 terminal call fails or returns bad data."""


@dataclass(frozen=True, slots=True)
class Mt5Symbol:
    """Relevant fields from an MT5 symbol record."""

    name: str
    description: str
    digits: int
    spread_points: int
    visible: bool


def list_symbols(search: str | None = None) -> tuple[Mt5Symbol, ...]:
    """List symbols visible to the logged-in terminal, optionally filtered."""
    if search is not None and not search.strip():
        raise ValueError("search must not be empty")
    module = _require_mt5()
    _ensure_terminal(module)
    raw = module.symbols_get()
    if raw is None:
        raise Mt5Error(f"symbols_get failed: {module.last_error()}")
    symbols = tuple(_parse_symbol(item) for item in raw)
    if search is None:
        return symbols
    needle = search.strip().casefold()
    return tuple(
        item
        for item in symbols
        if needle in item.name.casefold() or needle in item.description.casefold()
    )


def account_info() -> dict[str, object]:
    """Return the logged-in account identity for reporting purposes."""
    module = _require_mt5()
    _ensure_terminal(module)
    info = module.account_info()
    if info is None:
        raise Mt5Error(f"account_info failed: {module.last_error()}")
    return {
        "login": info.login,
        "server": info.server,
        "trade_mode": info.trade_mode,
        "currency": info.currency,
    }


def get_ticks(
    symbol: str,
    *,
    start_epoch_seconds: int,
    end_epoch_seconds: int,
) -> tuple[Tick, ...]:
    """Fetch historical ticks for an exact MT5 symbol name in [start, end].

    ``quote`` is the tick's ``last`` price when positive, otherwise the
    bid/ask midpoint. ``bid`` and ``ask`` are always recorded when present.
    """
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must not be empty")
    for name, value in (
        ("start_epoch_seconds", start_epoch_seconds),
        ("end_epoch_seconds", end_epoch_seconds),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= _MAX_EPOCH_SECONDS
        ):
            raise ValueError(
                f"{name} must be an epoch integer from 0 to {_MAX_EPOCH_SECONDS}"
            )
    if start_epoch_seconds > end_epoch_seconds:
        raise ValueError("start_epoch_seconds must not exceed end_epoch_seconds")

    module = _require_mt5()
    _ensure_terminal(module)
    normalized_symbol = symbol.strip()
    if not module.symbol_select(normalized_symbol, True):
        raise Mt5Error(
            f"symbol_select failed for {normalized_symbol!r}: {module.last_error()}"
        )
    start_dt = datetime.fromtimestamp(start_epoch_seconds, tz=UTC)
    end_dt = datetime.fromtimestamp(end_epoch_seconds, tz=UTC)
    raw_ticks = module.copy_ticks_range(
        normalized_symbol,
        start_dt,
        end_dt,
        module.COPY_TICKS_ALL,
    )
    if raw_ticks is None:
        raise Mt5Error(f"copy_ticks_range failed: {module.last_error()}")

    receive_epoch_ms = time_ns() // 1_000_000
    ticks: list[Tick] = []
    previous_epoch_ms: int | None = None
    for index, raw in enumerate(raw_ticks):
        tick = _convert_tick(raw, normalized_symbol, receive_epoch_ms, index)
        if (
            start_epoch_seconds * 1_000
            <= tick.epoch_ms
            <= end_epoch_seconds * 1_000 + 999
        ):
            if previous_epoch_ms is not None and tick.epoch_ms < previous_epoch_ms:
                raise Mt5Error("copy_ticks_range returned non-chronological ticks")
            ticks.append(tick)
            previous_epoch_ms = tick.epoch_ms
    return tuple(ticks)


def shutdown() -> None:
    """Detach from the terminal if the package is available."""
    if _mt5 is not None:
        _mt5.shutdown()


def _require_mt5() -> Any:
    if _mt5 is None:
        raise Mt5Error(
            "MetaTrader5 package is not installed; it is only available on "
            "Windows with the MT5 terminal present"
        )
    return _mt5


def _ensure_terminal(module: Any) -> None:
    if module.terminal_info() is not None:
        return
    if not module.initialize():
        raise Mt5Error(f"MetaTrader5 initialize failed: {module.last_error()}")


def _parse_symbol(value: object) -> Mt5Symbol:
    name = getattr(value, "name", None)
    description = getattr(value, "description", None)
    digits = getattr(value, "digits", None)
    spread = getattr(value, "spread", None)
    visible = getattr(value, "visible", None)
    if not isinstance(name, str) or not name:
        raise Mt5Error("MT5 symbol record is missing a name")
    if not isinstance(description, str):
        description = ""
    if isinstance(digits, bool) or not isinstance(digits, int):
        raise Mt5Error(f"MT5 symbol {name!r} has invalid digits")
    if isinstance(spread, bool) or not isinstance(spread, int):
        raise Mt5Error(f"MT5 symbol {name!r} has invalid spread")
    if not isinstance(visible, bool):
        raise Mt5Error(f"MT5 symbol {name!r} has invalid visibility")
    return Mt5Symbol(
        name=name,
        description=description,
        digits=digits,
        spread_points=spread,
        visible=visible,
    )


def _tick_field(raw: object, name: str) -> object:
    try:
        return raw[name]  # numpy.void structured-array records
    except (TypeError, KeyError, IndexError):
        return getattr(raw, name, None)


def _convert_tick(
    raw: object,
    symbol: str,
    receive_epoch_ms: int,
    index: int,
) -> Tick:
    epoch_ms = _tick_field(raw, "time_msc")
    bid = _tick_field(raw, "bid")
    ask = _tick_field(raw, "ask")
    last = _tick_field(raw, "last")
    for name, value in (("time_msc", epoch_ms), ("bid", bid), ("ask", ask)):
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            raise Mt5Error(f"MT5 tick at index {index} has invalid {name}")
        if isinstance(value, float) and not math.isfinite(value):
            raise Mt5Error(f"MT5 tick at index {index} has non-finite {name}")
    if not isinstance(epoch_ms, numbers.Integral) or int(epoch_ms) <= 0:
        raise Mt5Error(f"MT5 tick at index {index} has invalid time_msc")
    decimal_bid = Decimal(str(bid))
    decimal_ask = Decimal(str(ask))
    if decimal_bid <= 0 or decimal_ask <= 0:
        raise Mt5Error(f"MT5 tick at index {index} has non-positive prices")
    if decimal_bid > decimal_ask:
        raise Mt5Error(f"MT5 tick at index {index} has bid above ask")
    if not isinstance(last, numbers.Real) or isinstance(last, bool):
        last = 0.0
    if isinstance(last, float) and not math.isfinite(last):
        last = 0.0
    if last > 0:
        quote = Decimal(str(last))
    else:
        quote = (decimal_bid + decimal_ask) / 2
    try:
        return Tick(
            symbol=symbol,
            epoch_ms=int(epoch_ms),
            quote=quote,
            receive_epoch_ms=receive_epoch_ms,
            bid=decimal_bid,
            ask=decimal_ask,
        )
    except ValueError as error:
        raise Mt5Error(f"invalid MT5 tick at index {index}: {error}") from error
