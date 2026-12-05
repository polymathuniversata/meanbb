"""Bounded pagination for historical Deriv tick data."""

from __future__ import annotations

import math

from meanbb.data import Tick
from meanbb.providers import deriv

_MAX_PAGES = 10_000
_DEFAULT_MAX_PAGES = 1_000


async def get_historical_ticks(
    app_id: int,
    symbol: str,
    *,
    start_epoch_seconds: int,
    end_epoch_seconds: int,
    page_size: int = deriv.MAX_TICK_COUNT,
    max_pages: int = _DEFAULT_MAX_PAGES,
    timeout_seconds: float = 15,
) -> tuple[Tick, ...]:
    """Fetch a complete, chronological tick range using bounded API pages.

    Full pages are traversed backwards from ``end_epoch_seconds``. Each
    continuation overlaps the previous page at one timestamp; that single
    record is removed only when its normalized source fields match exactly.
    """
    _validate_inputs(
        app_id,
        symbol,
        start_epoch_seconds,
        end_epoch_seconds,
        page_size,
        max_pages,
        timeout_seconds,
    )
    normalized_symbol = symbol.strip()
    cursor = end_epoch_seconds
    newer_page: tuple[Tick, ...] | None = None
    combined: list[Tick] = []

    for _ in range(max_pages):
        page = await deriv.get_tick_history(
            app_id,
            normalized_symbol,
            count=page_size,
            start_epoch_seconds=start_epoch_seconds,
            end_epoch_seconds=cursor,
            timeout_seconds=timeout_seconds,
        )
        _validate_page(page, normalized_symbol, start_epoch_seconds, cursor, page_size)

        if newer_page is None:
            combined = list(page)
        else:
            boundary_ms = newer_page[0].epoch_ms
            older_boundary = [tick for tick in page if tick.epoch_ms == boundary_ms]
            newer_boundary = [
                tick for tick in newer_page if tick.epoch_ms == boundary_ms
            ]
            if len(older_boundary) != 1 or len(newer_boundary) != 1:
                raise deriv.DerivApiError(
                    "ambiguous duplicate-time tick records at page boundary"
                )
            if _record_identity(older_boundary[0]) != _record_identity(
                newer_boundary[0]
            ):
                raise deriv.DerivApiError(
                    "tick records at page boundary do not match exactly"
                )
            if page[-1].epoch_ms != boundary_ms:
                raise deriv.DerivApiError(
                    "history pages do not overlap at the requested boundary"
                )
            if page[0].epoch_ms >= boundary_ms:
                raise deriv.DerivApiError("history pagination made no progress")

            combined = [*page[:-1], *combined]

        oldest_seconds = page[0].epoch_ms // 1_000
        if len(page) < page_size:
            return tuple(combined)
        if oldest_seconds == start_epoch_seconds:
            raise deriv.DerivApiError(
                "cannot demonstrate complete history coverage at requested start"
            )
        if oldest_seconds < start_epoch_seconds:
            raise deriv.DerivApiError("history page crossed the requested start")
        if newer_page is not None and oldest_seconds >= cursor:
            raise deriv.DerivApiError("history pagination made no progress")

        newer_page = page
        cursor = oldest_seconds

    raise deriv.DerivApiError(
        f"history retrieval exceeded the maximum of {max_pages} pages"
    )


def _validate_inputs(
    app_id: int,
    symbol: str,
    start_epoch_seconds: int,
    end_epoch_seconds: int,
    page_size: int,
    max_pages: int,
    timeout_seconds: float,
) -> None:
    if isinstance(app_id, bool) or not isinstance(app_id, int) or app_id <= 0:
        raise ValueError("app_id must be a positive integer")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must not be empty")
    for name, value in (
        ("start_epoch_seconds", start_epoch_seconds),
        ("end_epoch_seconds", end_epoch_seconds),
    ):
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= 9_999_999_999
        ):
            raise ValueError(f"{name} must be an epoch integer from 0 to 9999999999")
    if start_epoch_seconds > end_epoch_seconds:
        raise ValueError("start_epoch_seconds must not exceed end_epoch_seconds")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 2 <= page_size <= deriv.MAX_TICK_COUNT
    ):
        raise ValueError(
            f"page_size must be an integer from 2 to {deriv.MAX_TICK_COUNT}"
        )
    if (
        isinstance(max_pages, bool)
        or not isinstance(max_pages, int)
        or not 1 <= max_pages <= _MAX_PAGES
    ):
        raise ValueError(f"max_pages must be an integer from 1 to {_MAX_PAGES}")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        raise ValueError("timeout_seconds must be finite and positive")


def _validate_page(
    page: object,
    symbol: str,
    start_epoch_seconds: int,
    end_epoch_seconds: int,
    page_size: int,
) -> None:
    if not isinstance(page, tuple) or not page:
        raise deriv.DerivApiError("ticks_history returned an empty or unexpected page")
    if len(page) > page_size:
        raise deriv.DerivApiError("ticks_history page exceeded the requested count")
    previous_ms: int | None = None
    for tick in page:
        if not isinstance(tick, Tick):
            raise deriv.DerivApiError(
                "ticks_history page contains an unexpected record"
            )
        if tick.symbol != symbol:
            raise deriv.DerivApiError(
                "ticks_history page contains an unexpected symbol"
            )
        if tick.epoch_ms % 1_000:
            raise deriv.DerivApiError(
                "ticks_history timestamp is not an integer epoch second"
            )
        tick_seconds = tick.epoch_ms // 1_000
        if not start_epoch_seconds <= tick_seconds <= end_epoch_seconds:
            raise deriv.DerivApiError("ticks_history page is outside requested bounds")
        if previous_ms is not None and tick.epoch_ms < previous_ms:
            raise deriv.DerivApiError("ticks_history page is not chronological")
        previous_ms = tick.epoch_ms


def _record_identity(tick: Tick) -> tuple[object, ...]:
    return (
        tick.symbol,
        tick.epoch_ms,
        tick.quote,
        tick.bid,
        tick.ask,
        tick.sequence,
    )
