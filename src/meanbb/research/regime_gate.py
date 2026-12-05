"""Causal ADF/OU half-life gate evaluated at candidate band crossings."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from meanbb.data import Bar
from meanbb.indicators import calculate_bollinger
from meanbb.research.mean_reversion import (
    MeanReversionConfig,
    assess_mean_reversion,
)
from meanbb.strategy.signals import is_entry_crossing


@dataclass(frozen=True, slots=True)
class RegimeGateReport:
    """Per-bar eligibility flags plus candidate-crossing diagnostics."""

    flags: tuple[bool, ...]
    candidate_bars: tuple[int, ...]
    eligible_bars: tuple[int, ...]
    blocked_reason_counts: tuple[tuple[str, int], ...]


def evaluate_regime_gate(
    bars: Sequence[Bar],
    *,
    config: MeanReversionConfig | None = None,
    bollinger_period: int = 20,
    bollinger_multiplier: Decimal = Decimal("2"),
    bollinger_ddof: int = 0,
    entry_z_score: Decimal = Decimal("2"),
) -> RegimeGateReport:
    """Evaluate the ADF and OU half-life gate only at entry crossings.

    The crossing for bar ``i`` uses only closes at or before ``i``, and its ADF
    window ends at ``i``, so the gate is causal and deterministic. Bars that
    are not candidate crossings are flagged ineligible without running the
    statistical test. An ineligible candidate blocks a new entry; the gate is a
    research precondition and never an edge or profitability claim.
    """
    if config is None:
        config = MeanReversionConfig()
    if not isinstance(config, MeanReversionConfig):
        raise ValueError("config must be MeanReversionConfig")
    if (
        not isinstance(entry_z_score, Decimal)
        or not entry_z_score.is_finite()
        or entry_z_score <= 0
    ):
        raise ValueError("entry_z_score must be a finite positive Decimal")
    if any(not isinstance(bar, Bar) or not bar.is_closed for bar in bars):
        raise ValueError("regime gate requires immutable closed Bar values")

    closes: list[Decimal] = []
    previous_z_score: Decimal | None = None
    flags: list[bool] = []
    candidates: list[int] = []
    eligible: list[int] = []
    blocked: Counter[str] = Counter()

    for index, bar in enumerate(bars):
        closes.append(bar.close)
        bands = calculate_bollinger(
            closes[-bollinger_period:],
            period=bollinger_period,
            multiplier=bollinger_multiplier,
            ddof=bollinger_ddof,
        )
        current_z_score = bands.z_score if bands is not None else None
        crossed = is_entry_crossing(previous_z_score, current_z_score, entry_z_score)
        previous_z_score = current_z_score
        if not crossed:
            flags.append(False)
            continue

        candidates.append(index)
        assessment = assess_mean_reversion(closes, config)
        blocked.update(assessment.reasons)
        if assessment.eligible:
            eligible.append(index)
            flags.append(True)
        else:
            flags.append(False)

    return RegimeGateReport(
        flags=tuple(flags),
        candidate_bars=tuple(candidates),
        eligible_bars=tuple(eligible),
        blocked_reason_counts=tuple(sorted(blocked.items())),
    )
