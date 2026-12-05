from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from meanbb.data import Tick
from meanbb.providers import deriv, history


def tick(epoch_seconds: int, quote: str) -> Tick:
    return Tick(
        symbol="1HZ75V",
        epoch_ms=epoch_seconds * 1_000,
        quote=Decimal(quote),
        receive_epoch_ms=epoch_seconds * 1_000,
    )


def test_get_historical_ticks_continues_through_bounded_pages(monkeypatch) -> None:
    calls: list[dict[str, object]] = []
    responses = iter(
        (
            (tick(7, "7"), tick(8, "8"), tick(9, "9")),
            (tick(5, "5"), tick(6, "6"), tick(7, "7")),
            (tick(3, "3"), tick(5, "5")),
        )
    )

    async def fake_get_tick_history(
        app_id: int,
        symbol: str,
        **kwargs: object,
    ) -> tuple[Tick, ...]:
        calls.append({"app_id": app_id, "symbol": symbol, **kwargs})
        return next(responses)

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    result = asyncio.run(
        history.get_historical_ticks(
            1234,
            " 1HZ75V ",
            start_epoch_seconds=1,
            end_epoch_seconds=9,
            page_size=3,
        )
    )

    assert [item.epoch_ms for item in result] == [
        3_000,
        5_000,
        6_000,
        7_000,
        8_000,
        9_000,
    ]
    assert [call["end_epoch_seconds"] for call in calls] == [9, 7, 5]
    assert all(call["count"] == 3 for call in calls)
    assert all(call["start_epoch_seconds"] == 1 for call in calls)
    assert all(call["symbol"] == "1HZ75V" for call in calls)


def test_get_historical_ticks_rejects_ambiguous_boundary(monkeypatch) -> None:
    responses = iter(
        (
            (tick(7, "7"), tick(8, "8"), tick(9, "9")),
            (tick(6, "6"), tick(7, "7.1"), tick(7, "7.2")),
        )
    )

    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        return next(responses)

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="ambiguous duplicate-time"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=9,
                page_size=3,
            )
        )


def test_get_historical_ticks_rejects_nonmatching_overlap(monkeypatch) -> None:
    responses = iter(
        (
            (tick(7, "7"), tick(8, "8"), tick(9, "9")),
            (tick(5, "5"), tick(7, "7.1")),
        )
    )

    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        return next(responses)

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="do not match exactly"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=9,
                page_size=3,
            )
        )


def test_get_historical_ticks_rejects_empty_incomplete_page(monkeypatch) -> None:
    responses = iter(
        (
            (tick(8, "8"), tick(9, "9")),
            (),
        )
    )

    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        return next(responses)

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="empty or unexpected page"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=9,
                page_size=2,
            )
        )


def test_get_historical_ticks_rejects_no_progress(monkeypatch) -> None:
    responses = iter(
        (
            (tick(7, "7"), tick(8, "8"), tick(9, "9")),
            (tick(7, "7"),),
        )
    )

    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        return next(responses)

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="made no progress"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=9,
                page_size=3,
            )
        )


def test_get_historical_ticks_stops_at_page_limit(monkeypatch) -> None:
    calls = 0

    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        nonlocal calls
        calls += 1
        return tick(7, "7"), tick(8, "8"), tick(9, "9")

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="exceeded the maximum of 1 pages"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=9,
                page_size=3,
                max_pages=1,
            )
        )

    assert calls == 1


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"start_epoch_seconds": True, "end_epoch_seconds": 10}, "start_epoch"),
        (
            {"start_epoch_seconds": 1, "end_epoch_seconds": 10, "page_size": 5_001},
            "page_size",
        ),
        (
            {"start_epoch_seconds": 1, "end_epoch_seconds": 10, "page_size": 1},
            "page_size",
        ),
        ({"start_epoch_seconds": 11, "end_epoch_seconds": 10}, "must not exceed"),
        (
            {"start_epoch_seconds": 1, "end_epoch_seconds": 10, "max_pages": 0},
            "max_pages",
        ),
    ],
)
def test_get_historical_ticks_validates_inputs(kwargs, message) -> None:
    args = {
        "start_epoch_seconds": 1,
        "end_epoch_seconds": 10,
    }
    args.update(kwargs)

    with pytest.raises(ValueError, match=message):
        asyncio.run(history.get_historical_ticks(1234, "1HZ75V", **args))


def test_get_historical_ticks_rejects_full_page_at_requested_start(
    monkeypatch,
) -> None:
    async def fake_get_tick_history(
        *args: object, **kwargs: object
    ) -> tuple[Tick, ...]:
        return tick(1, "1"), tick(2, "2")

    monkeypatch.setattr(history.deriv, "get_tick_history", fake_get_tick_history)

    with pytest.raises(deriv.DerivApiError, match="complete history coverage"):
        asyncio.run(
            history.get_historical_ticks(
                1234,
                "1HZ75V",
                start_epoch_seconds=1,
                end_epoch_seconds=2,
                page_size=2,
            )
        )
