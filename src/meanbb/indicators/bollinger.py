"""Bollinger Band calculation using decimal arithmetic."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class BollingerBands:
    """Band values for the last complete input window."""

    period: int
    mean: Decimal
    standard_deviation: Decimal
    upper: Decimal
    lower: Decimal
    z_score: Decimal | None


def calculate_bollinger(
    closes: Sequence[Decimal],
    period: int = 20,
    multiplier: Decimal = Decimal("2"),
    ddof: int = 0,
) -> BollingerBands | None:
    """Calculate bands from the latest ``period`` completed-bar closes.

    Returns ``None`` until a full window is available. If the window has zero
    variance, returns equal bands and an undefined z-score so callers can
    explicitly suppress signals.
    """
    if isinstance(period, bool) or not isinstance(period, int) or period < 2:
        raise ValueError("period must be an integer greater than or equal to 2")
    if not isinstance(multiplier, Decimal):
        raise ValueError("multiplier must be Decimal")
    if not multiplier.is_finite() or multiplier <= 0:
        raise ValueError("multiplier must be finite and positive")
    if isinstance(ddof, bool) or not isinstance(ddof, int) or ddof not in (0, 1):
        raise ValueError("ddof must be 0 (population) or 1 (sample)")
    if ddof == 1 and period < 2:
        raise ValueError("sample standard deviation requires at least two values")

    if any(not isinstance(close, Decimal) for close in closes):
        raise ValueError("all closes must be Decimal")
    if any(not close.is_finite() or close <= 0 for close in closes):
        raise ValueError("all closes must be finite and positive")
    if len(closes) < period:
        return None

    window = closes[-period:]
    mean = sum(window, Decimal(0)) / Decimal(period)
    sum_squared_deviations = sum(
        ((close - mean) ** 2 for close in window),
        Decimal(0),
    )
    standard_deviation = (sum_squared_deviations / Decimal(period - ddof)).sqrt()
    distance = multiplier * standard_deviation
    z_score = (
        (window[-1] - mean) / standard_deviation if standard_deviation != 0 else None
    )

    return BollingerBands(
        period=period,
        mean=mean,
        standard_deviation=standard_deviation,
        upper=mean + distance,
        lower=mean - distance,
        z_score=z_score,
    )
