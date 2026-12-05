from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest

from meanbb.providers import deriv


class FakeConnection:
    def __init__(self, responses: list[dict[str, object]]) -> None:
        self.responses = list(responses)
        self.sent: list[str] = []

    async def __aenter__(self) -> FakeConnection:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def send(self, message: str) -> None:
        self.sent.append(message)

    async def recv(self) -> str:
        return json.dumps(self.responses.pop(0))


def use_fake_connection(
    monkeypatch, responses: dict[str, object] | list[dict[str, object]]
) -> FakeConnection:
    if isinstance(responses, dict):
        responses = [responses]
    connection = FakeConnection(responses)

    def connect(uri: str, **kwargs: object) -> FakeConnection:
        assert uri == "wss://ws.derivws.com/websockets/v3?app_id=1234"
        assert kwargs["open_timeout"] == 15
        return connection

    monkeypatch.setattr(deriv.websockets, "connect", connect)
    return connection


def symbol_payload() -> dict[str, object]:
    return {
        "symbol": "1HZ75V",
        "display_name": "Volatility 75 (1s) Index",
        "market": "synthetic_index",
        "market_display_name": "Derived",
        "subgroup": "synthetic_index",
        "subgroup_display_name": "Continuous Indices",
        "exchange_is_open": 1,
        "is_trading_suspended": 0,
        "pip": 0.01,
    }


def test_get_active_symbols_requests_full_list_and_filters(monkeypatch) -> None:
    connection = use_fake_connection(
        monkeypatch,
        {
            "msg_type": "active_symbols",
            "req_id": 1,
            "active_symbols": [symbol_payload()],
        },
    )

    symbols = asyncio.run(deriv.get_active_symbols(1234, search="volatility 75"))

    request = json.loads(connection.sent[0])
    assert request == {"active_symbols": "full", "req_id": 1}
    assert len(symbols) == 1
    assert symbols[0].symbol == "1HZ75V"
    assert symbols[0].exchange_is_open is True
    assert symbols[0].is_trading_suspended is False
    assert symbols[0].pip == Decimal("0.01")


def authorize_response() -> dict[str, object]:
    return {
        "msg_type": "authorize",
        "authorize": {
            "loginid": "VRTC12345",
            "is_virtual": 1,
            "currency": "USD",
            "balance": 10000,
        },
    }


def active_symbols_response() -> dict[str, object]:
    return {
        "msg_type": "active_symbols",
        "req_id": 1,
        "active_symbols": [symbol_payload()],
    }


def test_get_account_active_symbols_authorizes_then_lists(monkeypatch) -> None:
    connection = use_fake_connection(
        monkeypatch,
        [authorize_response(), active_symbols_response()],
    )

    account, symbols = asyncio.run(
        deriv.get_account_active_symbols(1234, "token-abc", search="75")
    )

    assert json.loads(connection.sent[0]) == {"authorize": "token-abc"}
    assert json.loads(connection.sent[1]) == {
        "active_symbols": "full",
        "req_id": 1,
    }
    assert account.loginid == "VRTC12345"
    assert account.is_virtual == 1
    assert account.currency == "USD"
    assert account.balance == Decimal("10000")
    assert len(symbols) == 1
    assert symbols[0].symbol == "1HZ75V"


def test_get_account_active_symbols_surfaces_auth_error(monkeypatch) -> None:
    use_fake_connection(
        monkeypatch,
        {"error": {"code": "AuthorizationRequired", "message": "denied"}},
    )

    with pytest.raises(deriv.DerivApiError, match="AuthorizationRequired"):
        asyncio.run(deriv.get_account_active_symbols(1234, "bad-token"))


@pytest.mark.parametrize("token", ["", "   ", None])
def test_get_account_active_symbols_rejects_empty_token(token) -> None:
    with pytest.raises(ValueError, match="api_token"):
        asyncio.run(deriv.get_account_active_symbols(1234, token))


def test_get_account_active_symbols_rejects_pat_token() -> None:
    with pytest.raises(deriv.DerivApiError, match="OTP flow"):
        asyncio.run(deriv.get_account_active_symbols(1234, "pat_abc123"))


def test_get_tick_history_converts_seconds_and_decimal_prices(monkeypatch) -> None:
    connection = use_fake_connection(
        monkeypatch,
        {
            "msg_type": "history",
            "req_id": 2,
            "echo_req": {
                "ticks_history": "1HZ75V",
                "style": "ticks",
            },
            "history": {
                "times": [1_700_000_000, 1_700_000_001],
                "prices": [123.4501, 123.4502],
            },
        },
    )

    ticks = asyncio.run(
        deriv.get_tick_history(
            1234,
            "1HZ75V",
            count=2,
            start_epoch_seconds=1_700_000_000,
            end_epoch_seconds=1_700_000_001,
        )
    )

    request = json.loads(connection.sent[0])
    assert request == {
        "ticks_history": "1HZ75V",
        "count": 2,
        "end": "1700000001",
        "style": "ticks",
        "req_id": 2,
        "start": 1_700_000_000,
    }
    assert [tick.epoch_ms for tick in ticks] == [
        1_700_000_000_000,
        1_700_000_001_000,
    ]
    assert ticks[0].quote == Decimal("123.4501")


def test_get_tick_history_rejects_data_outside_requested_count_or_range(
    monkeypatch,
) -> None:
    use_fake_connection(
        monkeypatch,
        {
            "msg_type": "history",
            "req_id": 2,
            "echo_req": {"ticks_history": "1HZ75V", "style": "ticks"},
            "history": {"times": [100, 101], "prices": [1, 2]},
        },
    )

    with pytest.raises(deriv.DerivApiError, match="exceeded requested count"):
        asyncio.run(deriv.get_tick_history(1234, "1HZ75V", count=1))


def test_get_tick_history_rejects_tick_outside_explicit_range(monkeypatch) -> None:
    use_fake_connection(
        monkeypatch,
        {
            "msg_type": "history",
            "req_id": 2,
            "echo_req": {"ticks_history": "1HZ75V", "style": "ticks"},
            "history": {"times": [99], "prices": [1]},
        },
    )

    with pytest.raises(deriv.DerivApiError, match="outside requested range"):
        asyncio.run(
            deriv.get_tick_history(
                1234,
                "1HZ75V",
                start_epoch_seconds=100,
                end_epoch_seconds=101,
            )
        )


@pytest.mark.parametrize(
    ("times", "prices", "message"),
    [
        ([100, 101], [1], "non-empty and aligned"),
        ([101, 100], [1, 2], "must be chronological"),
        ([100], [float("inf")], "invalid JSON"),
        ([100], [0], "must be finite and positive"),
    ],
)
def test_get_tick_history_rejects_malformed_history(
    monkeypatch,
    times,
    prices,
    message,
) -> None:
    use_fake_connection(
        monkeypatch,
        {
            "msg_type": "history",
            "req_id": 2,
            "echo_req": {"ticks_history": "1HZ75V", "style": "ticks"},
            "history": {"times": times, "prices": prices},
        },
    )

    with pytest.raises(deriv.DerivApiError, match=message):
        asyncio.run(deriv.get_tick_history(1234, "1HZ75V", count=10))


def test_deriv_request_surfaces_api_errors(monkeypatch) -> None:
    use_fake_connection(
        monkeypatch,
        {
            "error": {"code": "InvalidAppID", "message": "Invalid application id"},
            "msg_type": "error",
        },
    )

    with pytest.raises(deriv.DerivApiError, match="InvalidAppID"):
        asyncio.run(deriv.get_active_symbols(1234))


@pytest.mark.parametrize(
    ("app_id", "count", "start", "end"),
    [
        (0, 1, None, None),
        (1234, 0, None, None),
        (1234, 5_001, None, None),
        (1234, 1, 10, 9),
    ],
)
def test_get_tick_history_rejects_invalid_request_values(app_id, count, start, end):
    with pytest.raises(ValueError):
        asyncio.run(
            deriv.get_tick_history(
                app_id,
                "1HZ75V",
                count=count,
                start_epoch_seconds=start,
                end_epoch_seconds=end,
            )
        )
