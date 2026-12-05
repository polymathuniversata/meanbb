from decimal import Decimal

import pytest

from meanbb.strategy import (
    Position,
    PositionSide,
    SignalAction,
)
from meanbb.strategy.signals import evaluate_signal


def evaluate(**overrides: object):
    values: dict[str, object] = {
        "bar_close_epoch_ms": 10_000,
        "bar_is_closed": True,
        "previous_z_score": Decimal("0"),
        "current_z_score": Decimal("-2.1"),
        "current_close": Decimal("90"),
        "current_mean": Decimal("100"),
        "regime_eligible": True,
        "data_quality_healthy": True,
        "enabled": True,
    }
    values.update(overrides)
    return evaluate_signal(**values)  # type: ignore[arg-type]


def test_long_entry_requires_downward_threshold_cross() -> None:
    signal = evaluate()
    assert signal.action is SignalAction.ENTER_LONG
    assert signal.reason == "lower_band_cross"


def test_short_entry_requires_upward_threshold_cross() -> None:
    signal = evaluate(
        previous_z_score=Decimal("1"),
        current_z_score=Decimal("2"),
    )
    assert signal.action is SignalAction.ENTER_SHORT
    assert signal.reason == "upper_band_cross"


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"data_quality_healthy": False}, "data_quality_block"),
        ({"bar_is_closed": False}, "bar_not_closed"),
        ({"regime_eligible": False}, "regime_block"),
        ({"enabled": False}, "experiment_disabled"),
        ({"previous_z_score": None}, "missing_previous_z_score"),
        (
            {"previous_z_score": Decimal("-2.1"), "current_z_score": Decimal("-2.2")},
            "no_entry_cross",
        ),
    ],
)
def test_entry_is_blocked_by_gates_or_without_a_new_cross(
    overrides: dict[str, object], reason: str
) -> None:
    signal = evaluate(**overrides)
    assert signal.action is SignalAction.HOLD
    assert signal.reason == reason


def test_open_long_exits_on_mean_cross_before_stop_or_time() -> None:
    signal = evaluate(
        current_z_score=Decimal("-4"),
        current_close=Decimal("101"),
        position=Position(PositionSide.LONG, entry_fill_epoch_ms=1_000),
        bar_close_epoch_ms=400_000,
    )
    assert signal.action is SignalAction.EXIT_LONG
    assert signal.reason == "mean_cross"


def test_open_short_exits_on_stop_threshold() -> None:
    signal = evaluate(
        current_z_score=Decimal("3.5"),
        current_close=Decimal("101"),
        position=Position(PositionSide.SHORT, entry_fill_epoch_ms=1_000),
    )
    assert signal.action is SignalAction.EXIT_SHORT
    assert signal.reason == "stop_z_score"


def test_open_position_time_stop_uses_modeled_fill_time() -> None:
    signal = evaluate(
        current_z_score=Decimal("1"),
        current_close=Decimal("99"),
        current_mean=Decimal("100"),
        position=Position(PositionSide.LONG, entry_fill_epoch_ms=1_000),
        bar_close_epoch_ms=301_000,
    )
    assert signal.action is SignalAction.EXIT_LONG
    assert signal.reason == "time_stop"


def test_no_exit_on_entry_bar_or_on_unhealthy_data() -> None:
    position = Position(PositionSide.LONG, entry_fill_epoch_ms=10_000)
    assert (
        evaluate(
            position=position,
            current_close=Decimal("101"),
        ).reason
        == "entry_bar"
    )
    assert (
        evaluate(
            position=position,
            current_close=Decimal("101"),
            bar_close_epoch_ms=11_000,
            data_quality_healthy=False,
        ).reason
        == "data_quality_block"
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"entry_z_score": Decimal("0")},
        {"entry_z_score": Decimal("2"), "stop_z_score": Decimal("2")},
        {"max_holding_ms": 0},
    ],
)
def test_rejects_invalid_strategy_parameters(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        evaluate(**overrides)


def test_rejects_invalid_position_state() -> None:
    with pytest.raises(ValueError):
        Position("long", 1)  # type: ignore[arg-type]
