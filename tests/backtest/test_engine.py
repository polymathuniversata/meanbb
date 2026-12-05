from decimal import Decimal

import pytest

from meanbb.backtest import (
    BacktestConfig,
    CostModel,
    replay_bars,
)
from meanbb.data import Bar
from meanbb.strategy import PositionSide


def bar(epoch_seconds: int, close: str) -> Bar:
    epoch_ms = epoch_seconds * 1_000
    price = Decimal(close)
    return Bar(
        symbol="TEST",
        interval_ms=1_000,
        open_epoch_ms=epoch_ms,
        close_epoch_ms=epoch_ms + 1_000,
        open=price,
        high=price,
        low=price,
        close=price,
        tick_count=1,
        first_tick_epoch_ms=epoch_ms,
        last_tick_epoch_ms=epoch_ms,
        gap_before_bars=0,
    )


def test_replays_entry_fill_after_delay_and_exits_on_mean_cross() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.append(bar(19, "101"))
    bars.append(bar(20, "90"))
    bars.append(bar(21, "91"))
    bars.append(bar(22, "100"))
    bars.append(bar(23, "100"))
    regime = [True] * len(bars)
    result = replay_bars(
        bars,
        regime,
        BacktestConfig(
            bollinger_period=20,
            entry_z_score=Decimal("2"),
            stop_z_score=Decimal("3.5"),
            entry_delay_ms=1_000,
        ),
    )

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.reason == "mean_cross"
    assert trade.entry.epoch_ms == 22_000
    assert trade.exit.epoch_ms == 24_000
    assert trade.entry.price == Decimal("91")
    assert trade.exit.price == Decimal("100")


def test_cost_model_reports_spread_slippage_and_commission() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.append(bar(19, "101"))
    bars.append(bar(20, "90"))
    bars.append(bar(21, "91"))
    bars.append(bar(22, "100"))
    bars.append(bar(23, "100"))
    cost = CostModel(
        spread_points=Decimal("2"),
        slippage_points=Decimal("1"),
        commission_points=Decimal("0.5"),
    )
    result = replay_bars(
        bars,
        [True] * len(bars),
        BacktestConfig(
            bollinger_period=20,
            entry_delay_ms=1_000,
            cost_model=cost,
        ),
    )

    assert len(result.trades) == 1
    assert result.total_spread_points == Decimal("4")
    assert result.total_slippage_points == Decimal("2")
    assert result.total_commission_points == Decimal("1")
    assert result.net_profit_points == result.trades[0].net_profit_points


def test_exit_fill_waits_for_the_configured_execution_delay() -> None:
    bars = [bar(index, "100") for index in range(19)]
    bars.append(bar(19, "101"))
    bars.append(bar(20, "90"))
    bars.append(bar(21, "91"))
    bars.append(bar(22, "100"))
    bars.append(bar(23, "100"))
    result = replay_bars(
        bars,
        [True] * len(bars),
        BacktestConfig(
            bollinger_period=20,
            entry_delay_ms=2_000,
        ),
    )

    assert not result.trades
    assert result.unclosed_position_side is PositionSide.LONG


def test_rejects_out_of_order_bars_and_gap_without_policy() -> None:
    bars = [bar(2, "100"), bar(1, "101")]
    with pytest.raises(ValueError):
        replay_bars(bars, [True, True])

    gapped = bar(3, "102")
    object.__setattr__(gapped, "gap_before_bars", 3)
    with pytest.raises(ValueError):
        replay_bars([gapped], [True])


def test_rejects_misaligned_regime_sequence() -> None:
    bars = [bar(index, "100") for index in range(20)]
    with pytest.raises(ValueError):
        replay_bars(bars, [True])


def test_rejects_unclosed_or_unrepresented_bar() -> None:
    bars = [bar(0, "100")]
    object.__setattr__(bars[0], "is_closed", False)
    with pytest.raises(ValueError):
        replay_bars(bars)
