"""ADF and OU-style half-life diagnostics for a trailing price window."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from statsmodels.tsa.stattools import adfuller


@dataclass(frozen=True, slots=True)
class MeanReversionConfig:
    """Pre-registered settings for the exploratory mean-reversion gate."""

    window_size: int = 1_000
    adf_max_lag: int = 10
    adf_significance: Decimal = Decimal("0.05")
    minimum_half_life_seconds: Decimal = Decimal("1")
    maximum_half_life_seconds: Decimal = Decimal("300")

    def __post_init__(self) -> None:
        if (
            isinstance(self.window_size, bool)
            or not isinstance(self.window_size, int)
            or self.window_size < 20
        ):
            raise ValueError("window_size must be an integer of at least 20")
        if (
            isinstance(self.adf_max_lag, bool)
            or not isinstance(self.adf_max_lag, int)
            or not 0 <= self.adf_max_lag < self.window_size - 1
        ):
            raise ValueError("adf_max_lag must be non-negative and smaller than window")
        for name, value in (
            ("adf_significance", self.adf_significance),
            ("minimum_half_life_seconds", self.minimum_half_life_seconds),
            ("maximum_half_life_seconds", self.maximum_half_life_seconds),
        ):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{name} must be a finite positive Decimal")
        if self.adf_significance >= 1:
            raise ValueError("adf_significance must be less than 1")
        if self.minimum_half_life_seconds >= self.maximum_half_life_seconds:
            raise ValueError("minimum half-life must be less than maximum half-life")


@dataclass(frozen=True, slots=True)
class MeanReversionAssessment:
    """Statistical diagnostics and explicit reasons for a gate decision."""

    eligible: bool
    reasons: tuple[str, ...]
    observations: int
    adf_statistic: float | None
    adf_p_value: float | None
    adf_used_lag: int | None
    ar1_coefficient: float | None
    half_life_seconds: float | None


def assess_mean_reversion(
    closes: Sequence[Decimal],
    config: MeanReversionConfig = MeanReversionConfig(),
) -> MeanReversionAssessment:
    """Assess the latest closed-price window using ADF and AR(1) half-life.

    Prices are converted to binary floats only at the statistical-library
    boundary. This is a research diagnostic, not proof of trading edge.
    """
    if any(not isinstance(close, Decimal) for close in closes):
        raise ValueError("all closes must be Decimal")
    if any(not close.is_finite() or close <= 0 for close in closes):
        raise ValueError("all closes must be finite and positive")
    window = closes[-config.window_size :]
    if len(window) < config.window_size:
        return MeanReversionAssessment(
            eligible=False,
            reasons=("insufficient_history",),
            observations=len(window),
            adf_statistic=None,
            adf_p_value=None,
            adf_used_lag=None,
            ar1_coefficient=None,
            half_life_seconds=None,
        )

    values = [float(close) for close in window]
    if any(not math.isfinite(value) for value in values):
        raise ValueError("prices exceed the finite range supported by statistics")
    if len(set(values)) < 2:
        return MeanReversionAssessment(
            eligible=False,
            reasons=("constant_price_window",),
            observations=len(values),
            adf_statistic=None,
            adf_p_value=None,
            adf_used_lag=None,
            ar1_coefficient=None,
            half_life_seconds=None,
        )

    adf_result = adfuller(
        values,
        maxlag=config.adf_max_lag,
        regression="c",
        autolag="AIC",
        result_object=True,
    )
    adf_statistic = adf_result.statistic
    adf_p_value = adf_result.pvalue
    used_lag = adf_result.lags
    ar1_coefficient = _estimate_ar1_coefficient(values)
    half_life = _calculate_half_life(ar1_coefficient)

    reasons: list[str] = []
    if adf_p_value > float(config.adf_significance):
        reasons.append("adf_unit_root_not_rejected")
    if not 0 < ar1_coefficient < 1:
        reasons.append("ar1_not_mean_reverting")
    if half_life is None or not (
        float(config.minimum_half_life_seconds)
        <= half_life
        <= float(config.maximum_half_life_seconds)
    ):
        reasons.append("half_life_outside_range")

    return MeanReversionAssessment(
        eligible=not reasons,
        reasons=tuple(reasons),
        observations=len(values),
        adf_statistic=float(adf_statistic),
        adf_p_value=float(adf_p_value),
        adf_used_lag=int(used_lag),
        ar1_coefficient=ar1_coefficient,
        half_life_seconds=half_life,
    )


def _estimate_ar1_coefficient(values: Sequence[float]) -> float:
    """Estimate phi from Δx = alpha + beta*x[-1], with phi = 1 + beta."""
    previous = values[:-1]
    changes = [
        current - prior for prior, current in zip(previous, values[1:], strict=True)
    ]
    mean_previous = math.fsum(previous) / len(previous)
    mean_changes = math.fsum(changes) / len(changes)
    denominator = math.fsum((value - mean_previous) ** 2 for value in previous)
    if denominator == 0:
        return math.nan
    slope = (
        math.fsum(
            (prior - mean_previous) * (change - mean_changes)
            for prior, change in zip(previous, changes, strict=True)
        )
        / denominator
    )
    return 1.0 + slope


def _calculate_half_life(ar1_coefficient: float) -> float | None:
    if not 0 < ar1_coefficient < 1:
        return None
    half_life = -math.log(2) / math.log(ar1_coefficient)
    return half_life if math.isfinite(half_life) else None
