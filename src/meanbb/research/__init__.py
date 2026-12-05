"""Statistical research tools for mean-reversion hypotheses."""

from meanbb.research.controls import (
    DEFAULT_OU_HALF_LIVES_SECONDS,
    ControlArm,
    ControlStudy,
    ShuffleNull,
    run_control_study,
    shuffle_returns,
    simulate_ou_bars,
    simulate_random_walk_bars,
)
from meanbb.research.mean_reversion import (
    MeanReversionAssessment,
    MeanReversionConfig,
    assess_mean_reversion,
)
from meanbb.research.regime_gate import RegimeGateReport, evaluate_regime_gate

__all__ = [
    "DEFAULT_OU_HALF_LIVES_SECONDS",
    "ControlArm",
    "ControlStudy",
    "MeanReversionAssessment",
    "MeanReversionConfig",
    "RegimeGateReport",
    "ShuffleNull",
    "assess_mean_reversion",
    "evaluate_regime_gate",
    "run_control_study",
    "shuffle_returns",
    "simulate_ou_bars",
    "simulate_random_walk_bars",
]
