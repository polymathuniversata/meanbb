"""Read-only public market-data calls to the Deriv WebSocket API."""

from __future__ import annotations

import asyncio
import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from time import time_ns
from typing import Any
from urllib.parse import quote

import websockets
from websockets.exceptions import WebSocketException

from meanbb.data import Tick

MAX_TICK_COUNT = 5_000
_ACTIVE_SYMBOLS_REQ_ID = 1
_TICKS_HISTORY_REQ_ID = 2


class DerivApiError(RuntimeError):
    """Raised when a Deriv API request or response is unsuccessful."""


@dataclass(frozen=True, slots=True)
class DerivAccount:
    """Account identity fields returned by an authorized Deriv session."""

    loginid: str
    is_virtual: int
    currency: str
    balance: Decimal


@dataclass(frozen=True, slots=True)
class DerivSymbol:
    """Relevant fields from Deriv's active-symbol response."""

    symbol: str
    display_name: str
    market: str
    market_display_name: str
    subgroup: str
    subgroup_display_name: str
    exchange_is_open: bool
    is_trading_suspended: bool
    pip: Decimal


async def get_active_symbols(
    app_id: int,
    *,
    search: str | None = None,
    timeout_seconds: float = 15,
) -> tuple[DerivSymbol, ...]:
    """Fetch public active symbols; response is not account-authoritative."""
    if search is not None and not search.strip():
        raise ValueError("search must not be empty")
    payload = await _request(
        app_id,
        {"active_symbols": "full", "req_id": _ACTIVE_SYMBOLS_REQ_ID},
        expected_message="active_symbols",
        timeout_seconds=timeout_seconds,
    )
    raw_symbols = payload.get("active_symbols")
    if not isinstance(raw_symbols, list):
        raise DerivApiError("active_symbols response must contain a list")
    symbols = tuple(_parse_symbol(item) for item in raw_symbols)
    if search is None:
        return symbols
    return _filter_symbols(symbols, search)


def _filter_symbols(
    symbols: tuple[DerivSymbol, ...], search: str
) -> tuple[DerivSymbol, ...]:
    needle = search.strip().casefold()
    return tuple(
        item
        for item in symbols
        if needle in item.symbol.casefold()
        or needle in item.display_name.casefold()
        or needle in item.market_display_name.casefold()
        or needle in item.subgroup_display_name.casefold()
    )


async def get_account_active_symbols(
    app_id: int,
    api_token: str,
    *,
    search: str | None = None,
    timeout_seconds: float = 15,
) -> tuple[DerivAccount, tuple[DerivSymbol, ...]]:
    """Authorize with an API token, then fetch account-scoped active symbols."""
    if not isinstance(api_token, str) or not api_token.strip():
        raise ValueError("api_token must not be empty")
    if api_token.strip().startswith("pat_"):
        raise DerivApiError(
            "personal access tokens (pat_...) require the api.derivws.com "
            "OTP flow, which is not implemented; use a legacy API token "
            "or the public endpoint"
        )
    _validate_connection_args(app_id, timeout_seconds)
    url = _websocket_url(app_id)
    try:
        async with websockets.connect(
            url,
            open_timeout=timeout_seconds,
            close_timeout=timeout_seconds,
        ) as connection:
            auth_response = await _roundtrip(
                connection,
                {"authorize": api_token.strip()},
                expected_message="authorize",
                timeout_seconds=timeout_seconds,
            )
            account = _parse_account(auth_response)
            symbols_response = await _roundtrip(
                connection,
                {
                    "active_symbols": "full",
                    "req_id": _ACTIVE_SYMBOLS_REQ_ID,
                },
                expected_message="active_symbols",
                timeout_seconds=timeout_seconds,
            )
    except TimeoutError as error:
        raise DerivApiError("Deriv WebSocket request timed out") from error
    except (OSError, WebSocketException) as error:
        raise DerivApiError(f"Deriv WebSocket request failed: {error}") from error
    raw_symbols = symbols_response.get("active_symbols")
    if not isinstance(raw_symbols, list):
        raise DerivApiError("active_symbols response must contain a list")
    symbols = tuple(_parse_symbol(item) for item in raw_symbols)
    if search is not None:
        symbols = _filter_symbols(symbols, search)
    return account, symbols


async def get_tick_history(
    app_id: int,
    symbol: str,
    *,
    count: int = MAX_TICK_COUNT,
    start_epoch_seconds: int | None = None,
    end_epoch_seconds: int | None = None,
    timeout_seconds: float = 15,
) -> tuple[Tick, ...]:
    """Fetch a bounded historical tick batch as normalized local Tick values."""
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must not be empty")
    if (
        isinstance(count, bool)
        or not isinstance(count, int)
        or not 1 <= count <= MAX_TICK_COUNT
    ):
        raise ValueError(f"count must be an integer from 1 to {MAX_TICK_COUNT}")
    for name, value in (
        ("start_epoch_seconds", start_epoch_seconds),
        ("end_epoch_seconds", end_epoch_seconds),
    ):
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value < 0
            or value > 9_999_999_999
        ):
            raise ValueError(f"{name} must be an epoch integer from 0 to 9999999999")
    if (
        start_epoch_seconds is not None
        and end_epoch_seconds is not None
        and start_epoch_seconds > end_epoch_seconds
    ):
        raise ValueError("start_epoch_seconds must not exceed end_epoch_seconds")

    request: dict[str, int | str] = {
        "ticks_history": symbol.strip(),
        "count": count,
        "end": str(end_epoch_seconds) if end_epoch_seconds is not None else "latest",
        "style": "ticks",
        "req_id": _TICKS_HISTORY_REQ_ID,
    }
    if start_epoch_seconds is not None:
        request["start"] = start_epoch_seconds
    payload = await _request(
        app_id,
        request,
        expected_message="history",
        timeout_seconds=timeout_seconds,
    )
    _validate_echo(payload, symbol.strip())
    history = payload.get("history")
    if not isinstance(history, Mapping):
        raise DerivApiError("ticks_history response must contain history")
    times = history.get("times")
    prices = history.get("prices")
    if not isinstance(times, list) or not isinstance(prices, list):
        raise DerivApiError("ticks_history history must contain times and prices lists")
    if not times or len(times) != len(prices):
        raise DerivApiError(
            "ticks_history times and prices must be non-empty and aligned"
        )
    if len(times) > count:
        raise DerivApiError("ticks_history response exceeded requested count")
    receive_epoch_ms = time_ns() // 1_000_000
    ticks: list[Tick] = []
    previous_epoch_seconds: int | None = None
    for index, (epoch_seconds, price) in enumerate(zip(times, prices, strict=True)):
        if (
            isinstance(epoch_seconds, bool)
            or not isinstance(epoch_seconds, int)
            or epoch_seconds < 0
            or epoch_seconds > 9_999_999_999
        ):
            raise DerivApiError(f"tick timestamp at index {index} must be an integer")
        if (
            start_epoch_seconds is not None and epoch_seconds < start_epoch_seconds
        ) or (end_epoch_seconds is not None and epoch_seconds > end_epoch_seconds):
            raise DerivApiError(
                f"tick timestamp at index {index} falls outside requested range"
            )
        if (
            previous_epoch_seconds is not None
            and epoch_seconds < previous_epoch_seconds
        ):
            raise DerivApiError("ticks_history timestamps must be chronological")
        if isinstance(price, bool) or not isinstance(price, (int, float, Decimal)):
            raise DerivApiError(f"tick price at index {index} must be numeric")
        if isinstance(price, float) and not math.isfinite(price):
            raise DerivApiError(f"tick price at index {index} must be finite")
        if isinstance(price, Decimal) and not price.is_finite():
            raise DerivApiError(f"tick price at index {index} must be finite")
        try:
            ticks.append(
                Tick(
                    symbol=symbol.strip(),
                    epoch_ms=epoch_seconds * 1_000,
                    quote=price if isinstance(price, Decimal) else Decimal(str(price)),
                    receive_epoch_ms=receive_epoch_ms,
                )
            )
        except ValueError as error:
            raise DerivApiError(f"invalid tick at index {index}: {error}") from error
        previous_epoch_seconds = epoch_seconds
    return tuple(ticks)


async def _request(
    app_id: int,
    request: dict[str, Any],
    *,
    expected_message: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    _validate_connection_args(app_id, timeout_seconds)
    url = _websocket_url(app_id)
    try:
        async with websockets.connect(
            url,
            open_timeout=timeout_seconds,
            close_timeout=timeout_seconds,
        ) as connection:
            return await _roundtrip(
                connection,
                request,
                expected_message=expected_message,
                timeout_seconds=timeout_seconds,
            )
    except TimeoutError as error:
        raise DerivApiError("Deriv WebSocket request timed out") from error
    except (OSError, WebSocketException) as error:
        raise DerivApiError(f"Deriv WebSocket request failed: {error}") from error


async def _roundtrip(
    connection: Any,
    request: dict[str, Any],
    *,
    expected_message: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    await connection.send(json.dumps(request))
    raw_response = await asyncio.wait_for(
        connection.recv(),
        timeout=timeout_seconds,
    )
    try:
        response = json.loads(
            raw_response,
            parse_float=Decimal,
            parse_constant=_reject_json_constant,
        )
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise DerivApiError("Deriv returned invalid JSON") from error
    if not isinstance(response, dict):
        raise DerivApiError("Deriv response must be a JSON object")
    api_error = response.get("error")
    if api_error is not None:
        if isinstance(api_error, Mapping):
            code = api_error.get("code", "unknown")
            message = api_error.get("message", "unspecified API error")
            raise DerivApiError(f"Deriv API error {code}: {message}")
        raise DerivApiError("Deriv returned a malformed API error")
    if response.get("msg_type") != expected_message:
        raise DerivApiError(
            f"expected Deriv message {expected_message!r}, "
            f"received {response.get('msg_type')!r}"
        )
    if "req_id" in request and response.get("req_id") != request["req_id"]:
        raise DerivApiError("Deriv response request id does not match request")
    return response


def _validate_connection_args(app_id: int, timeout_seconds: float) -> None:
    if isinstance(app_id, bool) or not isinstance(app_id, int) or app_id <= 0:
        raise ValueError("app_id must be a positive integer")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise ValueError("timeout_seconds must be finite and positive")


def _websocket_url(app_id: int) -> str:
    override = os.environ.get("DERIV_WS_URL")
    if override and override.strip():
        return override.strip()
    return f"wss://ws.derivws.com/websockets/v3?app_id={quote(str(app_id))}"


def _parse_account(response: Mapping[str, Any]) -> DerivAccount:
    authorize = response.get("authorize")
    if not isinstance(authorize, Mapping):
        raise DerivApiError("authorize response must contain an authorize object")
    try:
        loginid = authorize["loginid"]
        is_virtual = authorize["is_virtual"]
        currency = authorize["currency"]
        balance = authorize["balance"]
    except KeyError as error:
        raise DerivApiError(
            f"authorize response is missing {error.args[0]!r}"
        ) from error
    if not isinstance(loginid, str) or not loginid:
        raise DerivApiError("authorize loginid must be a non-empty string")
    if isinstance(is_virtual, bool) or is_virtual not in (0, 1):
        raise DerivApiError("authorize is_virtual must be 0 or 1")
    if not isinstance(currency, str) or not currency:
        raise DerivApiError("authorize currency must be a non-empty string")
    if isinstance(balance, bool) or not isinstance(balance, (int, float, Decimal)):
        raise DerivApiError("authorize balance must be numeric")
    if isinstance(balance, float) and not math.isfinite(balance):
        raise DerivApiError("authorize balance must be finite")
    decimal_balance = balance if isinstance(balance, Decimal) else Decimal(str(balance))
    if not decimal_balance.is_finite():
        raise DerivApiError("authorize balance must be finite")
    return DerivAccount(
        loginid=loginid,
        is_virtual=is_virtual,
        currency=currency,
        balance=decimal_balance,
    )


def _first_str(value: Mapping[str, Any], *keys: str) -> str | None:
    for key in keys:
        item = value.get(key)
        if isinstance(item, str) and item:
            return item
    return None


def _parse_symbol(value: object) -> DerivSymbol:
    if not isinstance(value, Mapping):
        raise DerivApiError("active_symbols entries must be objects")
    # Two response schemas exist: the legacy API uses symbol/display_name/pip,
    # while the options endpoint uses underlying_symbol*/pip_size.
    symbol = _first_str(value, "symbol", "underlying_symbol")
    display_name = _first_str(value, "display_name", "underlying_symbol_name")
    market = _first_str(value, "market")
    market_display_name = _first_str(
        value, "market_display_name", "market", "submarket"
    )
    subgroup = _first_str(value, "subgroup")
    subgroup_display_name = _first_str(
        value, "subgroup_display_name", "subgroup", "submarket"
    )
    exchange_is_open = value.get("exchange_is_open")
    is_trading_suspended = value.get("is_trading_suspended")
    pip = value.get("pip", value.get("pip_size"))
    if symbol is None:
        raise DerivApiError("active_symbols entry is missing 'symbol'")
    if display_name is None:
        raise DerivApiError("active_symbols entry is missing 'display_name'")
    if market is None:
        raise DerivApiError("active_symbols entry is missing 'market'")
    if subgroup is None:
        raise DerivApiError("active_symbols entry is missing 'subgroup'")
    if market_display_name is None:
        raise DerivApiError("active_symbols entry is missing 'market_display_name'")
    if subgroup_display_name is None:
        raise DerivApiError("active_symbols entry is missing 'subgroup_display_name'")
    for name, item in (
        ("symbol", symbol),
        ("display_name", display_name),
        ("market", market),
        ("market_display_name", market_display_name),
        ("subgroup", subgroup),
        ("subgroup_display_name", subgroup_display_name),
    ):
        if not isinstance(item, str) or not item:
            raise DerivApiError(f"active_symbols {name} must be a non-empty string")
    for name, item in (
        ("exchange_is_open", exchange_is_open),
        ("is_trading_suspended", is_trading_suspended),
    ):
        if isinstance(item, bool) or not isinstance(item, int) or item not in (0, 1):
            raise DerivApiError(f"active_symbols {name} must be 0 or 1")
    if isinstance(pip, bool) or not isinstance(pip, (int, float, Decimal)):
        raise DerivApiError("active_symbols pip must be numeric")
    if isinstance(pip, float) and not math.isfinite(pip):
        raise DerivApiError("active_symbols pip must be finite")
    decimal_pip = pip if isinstance(pip, Decimal) else Decimal(str(pip))
    if not decimal_pip.is_finite() or decimal_pip <= 0:
        raise DerivApiError("active_symbols pip must be finite and positive")
    return DerivSymbol(
        symbol=symbol,
        display_name=display_name,
        market=market,
        market_display_name=market_display_name,
        subgroup=subgroup,
        subgroup_display_name=subgroup_display_name,
        exchange_is_open=bool(exchange_is_open),
        is_trading_suspended=bool(is_trading_suspended),
        pip=decimal_pip,
    )


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON number {value}")


def _validate_echo(response: Mapping[str, Any], symbol: str) -> None:
    echo_request = response.get("echo_req")
    if not isinstance(echo_request, Mapping):
        raise DerivApiError("ticks_history response is missing its echoed request")
    if echo_request.get("ticks_history") != symbol:
        raise DerivApiError("ticks_history response symbol does not match request")
    if echo_request.get("style", "ticks") != "ticks":
        raise DerivApiError("ticks_history response is not in tick mode")
