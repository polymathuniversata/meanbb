"""Fail-closed risk budget and latched pause controls.

These are account-independent safeguards. They do not convert risk budgets to
Deriv stake, contract size, or executable order quantity.
"""

from dataclasses import dataclass
from decimal import Decimal


class RiskResetError(RuntimeError):
    """Raised when a risk pause reset lacks required confirmations."""


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """Conservative candidate limits; not approved account settings."""

    risk_per_trade_fraction: Decimal = Decimal("0.0025")
    max_open_exposure_fraction: Decimal = Decimal("0.01")
    max_daily_loss_fraction: Decimal = Decimal("0.01")
    max_drawdown_fraction: Decimal = Decimal("0.05")
    max_consecutive_losses: int = 5
    max_tick_age_ms: int = 5_000
    max_spread_points: Decimal | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("risk_per_trade_fraction", self.risk_per_trade_fraction),
            ("max_open_exposure_fraction", self.max_open_exposure_fraction),
            ("max_daily_loss_fraction", self.max_daily_loss_fraction),
            ("max_drawdown_fraction", self.max_drawdown_fraction),
        ):
            if (
                not isinstance(value, Decimal)
                or not value.is_finite()
                or not 0 < value < 1
            ):
                raise ValueError(f"{name} must be a finite Decimal between 0 and 1")
        if (
            isinstance(self.max_consecutive_losses, bool)
            or not isinstance(self.max_consecutive_losses, int)
            or self.max_consecutive_losses <= 0
        ):
            raise ValueError("max_consecutive_losses must be a positive integer")
        if (
            isinstance(self.max_tick_age_ms, bool)
            or not isinstance(self.max_tick_age_ms, int)
            or self.max_tick_age_ms < 0
        ):
            raise ValueError("max_tick_age_ms must be a non-negative integer")
        if self.max_spread_points is not None and (
            not isinstance(self.max_spread_points, Decimal)
            or not self.max_spread_points.is_finite()
            or self.max_spread_points < 0
        ):
            raise ValueError("max_spread_points must be a finite non-negative Decimal")


@dataclass(frozen=True, slots=True)
class RiskInputs:
    """Snapshot required before allowing a new risk commitment."""

    account_equity: Decimal
    day_start_equity: Decimal
    peak_equity: Decimal
    open_risk_amount: Decimal
    proposed_risk_amount: Decimal
    consecutive_losses: int
    tick_age_ms: int | None
    spread_points: Decimal | None
    data_quality_healthy: bool
    broker_state_known: bool
    api_connected: bool
    symbol_matches: bool

    def __post_init__(self) -> None:
        for name, value in (
            ("account_equity", self.account_equity),
            ("day_start_equity", self.day_start_equity),
            ("peak_equity", self.peak_equity),
        ):
            _validate_positive_amount(name, value)
        if self.peak_equity < self.account_equity:
            raise ValueError(
                "peak_equity must be greater than or equal to account_equity"
            )
        for name, value in (("open_risk_amount", self.open_risk_amount),):
            _validate_nonnegative_amount(name, value)
        _validate_positive_amount("proposed_risk_amount", self.proposed_risk_amount)
        if (
            isinstance(self.consecutive_losses, bool)
            or not isinstance(self.consecutive_losses, int)
            or self.consecutive_losses < 0
        ):
            raise ValueError("consecutive_losses must be a non-negative integer")
        if self.tick_age_ms is not None and (
            isinstance(self.tick_age_ms, bool)
            or not isinstance(self.tick_age_ms, int)
            or self.tick_age_ms < 0
        ):
            raise ValueError("tick_age_ms must be a non-negative integer or None")
        if self.spread_points is not None:
            _validate_nonnegative_amount("spread_points", self.spread_points)
        for name, value in (
            ("data_quality_healthy", self.data_quality_healthy),
            ("broker_state_known", self.broker_state_known),
            ("api_connected", self.api_connected),
            ("symbol_matches", self.symbol_matches),
        ):
            if not isinstance(value, bool):
                raise ValueError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class RiskEvaluation:
    """Decision and budget for one proposed risk commitment."""

    approved: bool
    reasons: tuple[str, ...]
    allowed_risk_amount: Decimal


class RiskGuard:
    """Risk gate that latches any breach until explicitly reconciled/reset."""

    def __init__(self, limits: RiskLimits = RiskLimits()) -> None:
        if not isinstance(limits, RiskLimits):
            raise ValueError("limits must be RiskLimits")
        self.limits = limits
        self._latched_reasons: tuple[str, ...] = ()

    @property
    def paused(self) -> bool:
        return bool(self._latched_reasons)

    @property
    def pause_reasons(self) -> tuple[str, ...]:
        return self._latched_reasons

    def evaluate(self, inputs: RiskInputs) -> RiskEvaluation:
        if not isinstance(inputs, RiskInputs):
            raise ValueError("inputs must be RiskInputs")

        reasons: list[str] = []
        limits = self.limits
        equity = inputs.account_equity

        if not inputs.api_connected:
            reasons.append("api_disconnected")
        if not inputs.data_quality_healthy:
            reasons.append("data_quality_unhealthy")
        if not inputs.broker_state_known:
            reasons.append("broker_state_unknown")
        if not inputs.symbol_matches:
            reasons.append("symbol_mismatch")
        if inputs.tick_age_ms is None:
            reasons.append("tick_age_unknown")
        elif inputs.tick_age_ms > limits.max_tick_age_ms:
            reasons.append("stale_tick_stream")
        if inputs.spread_points is None:
            reasons.append("spread_unknown")
        elif limits.max_spread_points is None:
            reasons.append("spread_limit_unconfigured")
        elif inputs.spread_points > limits.max_spread_points:
            reasons.append("spread_limit_exceeded")
        if inputs.consecutive_losses >= limits.max_consecutive_losses:
            reasons.append("consecutive_loss_limit")

        daily_loss_fraction = max(
            Decimal("0"),
            (inputs.day_start_equity - equity) / inputs.day_start_equity,
        )
        if daily_loss_fraction >= limits.max_daily_loss_fraction:
            reasons.append("daily_loss_limit")

        drawdown_fraction = max(
            Decimal("0"),
            (inputs.peak_equity - equity) / inputs.peak_equity,
        )
        if drawdown_fraction >= limits.max_drawdown_fraction:
            reasons.append("max_drawdown_limit")

        open_exposure_cap = equity * limits.max_open_exposure_fraction
        per_trade_cap = equity * limits.risk_per_trade_fraction
        daily_loss_headroom = max(
            Decimal("0"),
            inputs.day_start_equity * limits.max_daily_loss_fraction
            - max(Decimal("0"), inputs.day_start_equity - equity)
            - inputs.open_risk_amount,
        )
        drawdown_headroom = max(
            Decimal("0"),
            inputs.peak_equity * limits.max_drawdown_fraction
            - max(Decimal("0"), inputs.peak_equity - equity)
            - inputs.open_risk_amount,
        )
        exposure_headroom = max(
            Decimal("0"),
            open_exposure_cap - inputs.open_risk_amount,
        )
        allowed_risk = min(
            per_trade_cap,
            daily_loss_headroom,
            drawdown_headroom,
            exposure_headroom,
        )
        if inputs.proposed_risk_amount > allowed_risk:
            reasons.append("proposed_risk_exceeds_budget")

        if reasons:
            self._latched_reasons = tuple(
                dict.fromkeys((*self._latched_reasons, *reasons))
            )
        if self._latched_reasons:
            reasons.extend(self._latched_reasons)
            reasons.append("risk_pause_latched")
        unique_reasons = tuple(dict.fromkeys(reasons))
        return RiskEvaluation(
            approved=not unique_reasons,
            reasons=unique_reasons,
            allowed_risk_amount=allowed_risk,
        )

    def reset(
        self,
        *,
        operator_acknowledged: bool,
        broker_reconciled: bool,
        data_quality_healthy: bool,
    ) -> None:
        """Clear a latched pause only after explicit recovery confirmations."""
        for name, value in (
            ("operator_acknowledged", operator_acknowledged),
            ("broker_reconciled", broker_reconciled),
            ("data_quality_healthy", data_quality_healthy),
        ):
            if not isinstance(value, bool):
                raise RiskResetError(f"{name} must be a boolean")
        if not operator_acknowledged:
            raise RiskResetError("operator acknowledgement is required")
        if not broker_reconciled:
            raise RiskResetError("broker reconciliation is required")
        if not data_quality_healthy:
            raise RiskResetError("healthy data is required")
        self._latched_reasons = ()


def _validate_positive_amount(name: str, value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ValueError(f"{name} must be a finite positive Decimal")


def _validate_nonnegative_amount(name: str, value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise ValueError(f"{name} must be a finite non-negative Decimal")
