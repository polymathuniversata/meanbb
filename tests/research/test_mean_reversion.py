import math
import random
from decimal import Decimal

import pytest

from meanbb.research import MeanReversionConfig, assess_mean_reversion


def stationary_prices(seed: int, count: int, phi: float) -> list[Decimal]:
    generator = random.Random(seed)
    state = 0.0
    values = []
    for _ in range(count):
        state = phi * state + generator.gauss(0, 0.2)
        values.append(Decimal(str(100 + state)))
    return values


def test_stationary_window_passes_and_reports_diagnostics() -> None:
    config = MeanReversionConfig(window_size=1_000, adf_max_lag=10)
    assessment = assess_mean_reversion(
        stationary_prices(seed=10, count=1_000, phi=0.9),
        config,
    )

    assert assessment.eligible
    assert assessment.reasons == ()
    assert assessment.observations == 1_000
    assert assessment.adf_p_value is not None and assessment.adf_p_value <= 0.05
    assert assessment.adf_used_lag is not None
    assert assessment.ar1_coefficient is not None
    assert math.isclose(assessment.ar1_coefficient, 0.9, abs_tol=0.05)
    assert assessment.half_life_seconds is not None


def test_random_walk_window_fails_unit_root_gate() -> None:
    generator = random.Random(123)
    state = 100.0
    values = []
    for _ in range(1_000):
        state += generator.gauss(0, 0.2)
        values.append(Decimal(str(state)))

    assessment = assess_mean_reversion(
        values,
        MeanReversionConfig(window_size=1_000),
    )

    assert not assessment.eligible
    assert "adf_unit_root_not_rejected" in assessment.reasons


def test_requires_full_trailing_window() -> None:
    assessment = assess_mean_reversion(
        stationary_prices(seed=10, count=999, phi=0.8),
        MeanReversionConfig(window_size=1_000),
    )

    assert not assessment.eligible
    assert assessment.reasons == ("insufficient_history",)
    assert assessment.adf_p_value is None


def test_constant_window_is_reported_without_running_adf() -> None:
    assessment = assess_mean_reversion(
        [Decimal("100")] * 1_000,
        MeanReversionConfig(window_size=1_000),
    )

    assert not assessment.eligible
    assert assessment.reasons == ("constant_price_window",)


@pytest.mark.parametrize(
    "closes",
    [
        [Decimal("1"), Decimal("NaN")],
        [Decimal("1"), Decimal("-1")],
        [Decimal("1"), 2.0],
    ],
)
def test_rejects_invalid_price_inputs(closes: list[Decimal]) -> None:
    with pytest.raises(ValueError):
        assess_mean_reversion(closes, MeanReversionConfig(window_size=20))


def test_config_rejects_invalid_lag_and_thresholds() -> None:
    with pytest.raises(ValueError):
        MeanReversionConfig(window_size=20, adf_max_lag=19)
    with pytest.raises(ValueError):
        MeanReversionConfig(adf_significance=Decimal("1"))
