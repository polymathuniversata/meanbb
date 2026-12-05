from decimal import Decimal

import pytest

from meanbb.indicators import BollingerBands, calculate_bollinger


def test_calculates_population_bands_for_latest_complete_window() -> None:
    result = calculate_bollinger(
        [Decimal("100"), Decimal("1"), Decimal("3")],
        period=2,
    )

    assert result == BollingerBands(
        period=2,
        mean=Decimal("2"),
        standard_deviation=Decimal("1"),
        upper=Decimal("4"),
        lower=Decimal("0"),
        z_score=Decimal("1"),
    )


def test_uses_sample_standard_deviation_when_requested() -> None:
    result = calculate_bollinger(
        [Decimal("1"), Decimal("3")],
        period=2,
        ddof=1,
    )

    assert result is not None
    assert result.standard_deviation == Decimal("2").sqrt()
    assert result.upper == Decimal("2") + Decimal("2") * Decimal("2").sqrt()


def test_returns_none_until_a_full_window_is_available() -> None:
    assert calculate_bollinger([Decimal("1")], period=2) is None


def test_zero_variance_returns_equal_bands_and_no_z_score() -> None:
    result = calculate_bollinger(
        [Decimal("5"), Decimal("5")],
        period=2,
    )

    assert result is not None
    assert result.upper == result.mean == result.lower
    assert result.z_score is None


@pytest.mark.parametrize(
    ("closes", "period", "multiplier", "ddof"),
    [
        ([Decimal("1"), Decimal("2")], 1, Decimal("2"), 0),
        ([Decimal("1"), Decimal("2")], True, Decimal("2"), 0),
        ([Decimal("1"), Decimal("2")], 2, Decimal("0"), 0),
        ([Decimal("1"), Decimal("2")], 2, Decimal("NaN"), 0),
        ([Decimal("1"), Decimal("2")], 2, Decimal("2"), 2),
        ([Decimal("1"), Decimal("NaN")], 2, Decimal("2"), 0),
        ([Decimal("1"), Decimal("-1")], 2, Decimal("2"), 0),
    ],
)
def test_rejects_invalid_inputs(
    closes: list[Decimal],
    period: int,
    multiplier: Decimal,
    ddof: int,
) -> None:
    with pytest.raises(ValueError):
        calculate_bollinger(closes, period, multiplier, ddof)
