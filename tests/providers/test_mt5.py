from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from meanbb.providers import mt5 as mt5_module


class FakeMt5:
    COPY_TICKS_ALL = 1

    def __init__(self) -> None:
        self.initialized = True
        self.symbols = []
        self.account = SimpleNamespace(
            login=123, server="Deriv-Demo", trade_mode=0, currency="USD"
        )
        self.tick_rows: list[dict[str, object]] | None = []
        self.select_ok = True
        self.range_error: tuple[int, str] | None = None

    def terminal_info(self):
        return object() if self.initialized else None

    def initialize(self) -> bool:
        self.initialized = True
        return True

    def last_error(self):
        return self.range_error or (1, "error")

    def symbols_get(self, pattern: str | None = None):
        return self.symbols

    def account_info(self):
        return self.account

    def symbol_select(self, symbol: str, enable: bool) -> bool:
        return self.select_ok

    def copy_ticks_range(self, symbol, date_from, date_to, flags):
        if self.range_error is not None:
            return None
        return self.tick_rows or []

    def shutdown(self) -> None:
        pass


def use_fake_mt5(monkeypatch, fake: FakeMt5 | None = None) -> FakeMt5:
    fake = fake or FakeMt5()
    monkeypatch.setattr(mt5_module, "_mt5", fake)
    return fake


def tick_row(
    time_msc: int,
    bid: float,
    ask: float,
    last: float = 0.0,
) -> dict[str, object]:
    return {
        "time": time_msc // 1_000,
        "bid": bid,
        "ask": ask,
        "last": last,
        "volume": 0,
        "time_msc": time_msc,
        "flags": 6,
        "volume_real": 0.0,
    }


def test_list_symbols_filters_by_search(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.symbols = [
        SimpleNamespace(
            name="Volatility 75 (1s) Index",
            description="1s ticks",
            digits=2,
            spread=122,
            visible=True,
        ),
        SimpleNamespace(
            name="EURUSD",
            description="Euro vs US Dollar",
            digits=5,
            spread=10,
            visible=True,
        ),
    ]

    symbols = mt5_module.list_symbols(search="volatility")

    assert [item.name for item in symbols] == ["Volatility 75 (1s) Index"]
    assert symbols[0].spread_points == 122


def test_get_ticks_uses_mid_quote_and_records_bid_ask(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.tick_rows = [
        tick_row(1_700_000_000_000, 100.0, 100.2),
        tick_row(1_700_000_001_000, 100.2, 100.4, last=100.5),
    ]

    ticks = mt5_module.get_ticks(
        "Volatility 75 (1s) Index",
        start_epoch_seconds=1_700_000_000,
        end_epoch_seconds=1_700_000_001,
    )

    assert len(ticks) == 2
    assert ticks[0].quote == Decimal("100.1")
    assert ticks[0].bid == Decimal("100.0")
    assert ticks[0].ask == Decimal("100.2")
    assert ticks[1].quote == Decimal("100.5")


def test_get_ticks_prefers_last_when_positive(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.tick_rows = [tick_row(1_700_000_000_000, 100.0, 100.2, last=100.15)]

    ticks = mt5_module.get_ticks(
        "SYMBOL",
        start_epoch_seconds=1_700_000_000,
        end_epoch_seconds=1_700_000_000,
    )

    assert ticks[0].quote == Decimal("100.15")


def test_get_ticks_rejects_out_of_range_rows(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.tick_rows = [tick_row(1_600_000_000_000, 100.0, 100.2)]

    ticks = mt5_module.get_ticks(
        "SYMBOL",
        start_epoch_seconds=1_700_000_000,
        end_epoch_seconds=1_700_000_001,
    )

    assert ticks == ()


def test_get_ticks_surfaces_copy_failure(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.range_error = (1, "no data")

    with pytest.raises(mt5_module.Mt5Error, match="copy_ticks_range"):
        mt5_module.get_ticks(
            "SYMBOL",
            start_epoch_seconds=1_700_000_000,
            end_epoch_seconds=1_700_000_001,
        )


def test_get_ticks_rejects_non_chronological(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.tick_rows = [
        tick_row(1_700_000_001_000, 100.0, 100.2),
        tick_row(1_700_000_000_000, 100.0, 100.2),
    ]

    with pytest.raises(mt5_module.Mt5Error, match="non-chronological"):
        mt5_module.get_ticks(
            "SYMBOL",
            start_epoch_seconds=1_700_000_000,
            end_epoch_seconds=1_700_000_001,
        )


def test_get_ticks_rejects_bad_prices(monkeypatch) -> None:
    fake = use_fake_mt5(monkeypatch)
    fake.tick_rows = [tick_row(1_700_000_000_000, 100.4, 100.2)]

    with pytest.raises(mt5_module.Mt5Error, match="bid above ask"):
        mt5_module.get_ticks(
            "SYMBOL",
            start_epoch_seconds=1_700_000_000,
            end_epoch_seconds=1_700_000_001,
        )


def test_missing_package_raises_mt5_error(monkeypatch) -> None:
    monkeypatch.setattr(mt5_module, "_mt5", None)

    with pytest.raises(mt5_module.Mt5Error, match="not installed"):
        mt5_module.list_symbols()


def test_account_info_reports_login(monkeypatch) -> None:
    use_fake_mt5(monkeypatch)

    info = mt5_module.account_info()

    assert info["login"] == 123
    assert info["server"] == "Deriv-Demo"
