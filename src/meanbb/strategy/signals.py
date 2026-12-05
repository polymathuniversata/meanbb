"""Closed-bar mean-reversion signal evaluation without order execution."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class SignalAction(StrEnum):
    """Action suggested by a single closed bar."""

    HOLD = "hold"
    ENTER_LONG = "enter_long"
    ENTER_SHORT = "enter_short"
    EXIT_LONG = "exit_long"
    EXIT_SHORT = "exit_short"


class PositionSide(StrEnum):
    LONG = "long"
    SHORT = "short"


@dataclass(frozen=True, slots=True)
class Position:
    """Research position state; entry time is the modeled fill time."""

    side: PositionSide
    entry_fill_epoch_ms: int

    def __post_init__(self) -> None:
        if not isinstance(self.side, PositionSide):
            raise ValueError("side must be a PositionSide")
        if (
            isinstance(self.entry_fill_epoch_ms, bool)
            or not isinstance(self.entry_fill_epoch_ms, int)
            or self.entry_fill_epoch_ms < 0
        ):
            raise ValueError("entry_fill_epoch_ms must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class Signal:
    """One deterministic decision tied to a completed bar close."""

    action: SignalAction
    bar_close_epoch_ms: int
    reason: str


def is_entry_crossing(
    previous_z_score: Decimal | None,
    current_z_score: Decimal | None,
    entry_z_score: Decimal = Decimal("2"),
) -> bool:
    """Return True only on a first crossing of an entry threshold.

    A crossing needs the previous z-score inside the threshold and the current
    one at or beyond it, so a z-score that stays outside never re-enters.
    """
    if previous_z_score is None or current_z_score is None:
        return False
    return (
        previous_z_score > -entry_z_score and current_z_score <= -entry_z_score
    ) or (previous_z_score < entry_z_score and current_z_score >= entry_z_score)


def evaluate_signal(
    *,
    bar_close_epoch_ms: int,
    bar_is_closed: bool,
    previous_z_score: Decimal | None,
    current_z_score: Decimal,
    current_close: Decimal,
    current_mean: Decimal,
    regime_eligible: bool,
    data_quality_healthy: bool,
    enabled: bool,
    position: Position | None = None,
    entry_z_score: Decimal = Decimal("2"),
    stop_z_score: Decimal = Decimal("3.5"),
    max_holding_ms: int = 300_000,
) -> Signal:
    """Evaluate one completed bar using explicit regime and quality gates."""
    if (
        isinstance(bar_close_epoch_ms, bool)
        or not isinstance(bar_close_epoch_ms, int)
        or bar_close_epoch_ms < 0
    ):
        raise ValueError("bar_close_epoch_ms must be a non-negative integer")
    if not isinstance(regime_eligible, bool):
        raise ValueError("regime_eligible must be a boolean")
    if not isinstance(data_quality_healthy, bool):
        raise ValueError("data_quality_healthy must be a boolean")
    if not isinstance(bar_is_closed, bool):
        raise ValueError("bar_is_closed must be a boolean")
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be a boolean")
    if position is not None and not isinstance(position, Position):
        raise ValueError("position must be a Position or None")
    for name, value in (
        ("current_z_score", current_z_score),
        ("current_close", current_close),
        ("current_mean", current_mean),
        ("entry_z_score", entry_z_score),
        ("stop_z_score", stop_z_score),
    ):
        if not isinstance(value, Decimal) or not value.is_finite():
            raise ValueError(f"{name} must be a finite Decimal")
    if previous_z_score is not None and (
        not isinstance(previous_z_score, Decimal) or not previous_z_score.is_finite()
    ):
        raise ValueError("previous_z_score must be a finite Decimal or None")
    if current_close <= 0 or current_mean <= 0:
        raise ValueError("current_close and current_mean must be positive")
    if entry_z_score <= 0 or stop_z_score <= entry_z_score:
        raise ValueError("stop_z_score must be greater than positive entry_z_score")
    if (
        isinstance(max_holding_ms, bool)
        or not isinstance(max_holding_ms, int)
        or max_holding_ms <= 0
    ):
        raise ValueError("max_holding_ms must be a positive integer")

    if not bar_is_closed:
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "bar_not_closed")
    if not data_quality_healthy:
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "data_quality_block")

    if position is not None:
        if bar_close_epoch_ms <= position.entry_fill_epoch_ms:
            return Signal(SignalAction.HOLD, bar_close_epoch_ms, "entry_bar")
        if position.side is PositionSide.LONG:
            if current_close >= current_mean:
                return Signal(SignalAction.EXIT_LONG, bar_close_epoch_ms, "mean_cross")
            if current_z_score <= -stop_z_score:
                return Signal(
                    SignalAction.EXIT_LONG,
                    bar_close_epoch_ms,
                    "stop_z_score",
                )
        else:
            if current_close <= current_mean:
                return Signal(SignalAction.EXIT_SHORT, bar_close_epoch_ms, "mean_cross")
            if current_z_score >= stop_z_score:
                return Signal(
                    SignalAction.EXIT_SHORT,
                    bar_close_epoch_ms,
                    "stop_z_score",
                )
        if bar_close_epoch_ms - position.entry_fill_epoch_ms >= max_holding_ms:
            action = (
                SignalAction.EXIT_LONG
                if position.side is PositionSide.LONG
                else SignalAction.EXIT_SHORT
            )
            return Signal(action, bar_close_epoch_ms, "time_stop")
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "position_open")

    if not enabled:
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "experiment_disabled")
    if not regime_eligible:
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "regime_block")
    if previous_z_score is None:
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "missing_previous_z_score")
    if not is_entry_crossing(previous_z_score, current_z_score, entry_z_score):
        return Signal(SignalAction.HOLD, bar_close_epoch_ms, "no_entry_cross")
    if current_z_score <= -entry_z_score:
        return Signal(SignalAction.ENTER_LONG, bar_close_epoch_ms, "lower_band_cross")
    return Signal(SignalAction.ENTER_SHORT, bar_close_epoch_ms, "upper_band_cross")
