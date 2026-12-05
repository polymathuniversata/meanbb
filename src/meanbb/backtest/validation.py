"""Chronological walk-forward splits and per-trade robustness diagnostics."""

import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from meanbb.backtest.engine import (
    BacktestConfig,
    BacktestResult,
    CostModel,
    replay_bars,
)
from meanbb.data import Bar


@dataclass(frozen=True, slots=True)
class WalkForwardFold:
    """Half-open training and validation index ranges."""

    train_start: int
    train_end: int
    validation_start: int
    validation_end: int


@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    """Descriptive trade-level metrics; none imply statistical significance."""

    trade_count: int
    win_rate: Decimal | None
    expectancy_points: Decimal | None
    median_net_points: Decimal | None
    profit_factor: Decimal | None
    max_drawdown_points: Decimal | None
    trade_sharpe: float | None
    bootstrap_expectancy_ci: tuple[Decimal, Decimal] | None


@dataclass(frozen=True, slots=True)
class WalkForwardRun:
    """Backtest output and metrics for one chronological validation fold."""

    fold: WalkForwardFold
    result: BacktestResult
    metrics: PerformanceMetrics


@dataclass(frozen=True, slots=True)
class WalkForwardSummary:
    """Aggregate view of fold outcomes, including incomplete-window count."""

    fold_count: int
    windows_with_trades: int
    positive_windows: int
    positive_window_fraction: Decimal | None
    median_net_profit_points: Decimal | None
    worst_net_profit_points: Decimal | None
    incomplete_windows: int


@dataclass(frozen=True, slots=True)
class RobustnessScenario:
    """Named one-factor configuration change for sensitivity analysis."""

    name: str
    config: BacktestConfig


def create_walk_forward_folds(
    observation_count: int,
    train_size: int,
    validation_size: int,
    *,
    step_size: int | None = None,
    purge_bars: int = 0,
    embargo_bars: int = 0,
) -> tuple[WalkForwardFold, ...]:
    """Create rolling chronological folds with an explicit gap at boundaries.

    The training segment ends ``purge_bars`` before its nominal end; validation
    starts ``embargo_bars`` after that nominal end. Training and validation
    ranges are half-open and never overlap.
    """
    for name, value in (
        ("observation_count", observation_count),
        ("train_size", train_size),
        ("validation_size", validation_size),
        ("purge_bars", purge_bars),
        ("embargo_bars", embargo_bars),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer")
    if train_size == 0 or validation_size == 0:
        raise ValueError("train_size and validation_size must be positive")
    if purge_bars >= train_size:
        raise ValueError("purge_bars must be smaller than train_size")
    if step_size is None:
        step_size = validation_size
    if isinstance(step_size, bool) or not isinstance(step_size, int) or step_size <= 0:
        raise ValueError("step_size must be a positive integer")

    folds: list[WalkForwardFold] = []
    train_start = 0
    while True:
        nominal_train_end = train_start + train_size
        validation_start = nominal_train_end + embargo_bars
        validation_end = validation_start + validation_size
        if validation_end > observation_count:
            break
        folds.append(
            WalkForwardFold(
                train_start=train_start,
                train_end=nominal_train_end - purge_bars,
                validation_start=validation_start,
                validation_end=validation_end,
            )
        )
        train_start += step_size
    return tuple(folds)


def calculate_performance_metrics(
    result: BacktestResult,
    *,
    bootstrap_samples: int = 2_000,
    confidence_level: Decimal = Decimal("0.95"),
    random_seed: int = 0,
) -> PerformanceMetrics:
    """Calculate descriptive completed-trade metrics and a bootstrap CI.

    The Sharpe-like value is per-trade and is not annualized. The bootstrap
    resamples completed net trade outcomes and does not model dependence
    between trades; it is a descriptive diagnostic, not an approval test.
    """
    if not isinstance(bootstrap_samples, int) or isinstance(bootstrap_samples, bool):
        raise ValueError("bootstrap_samples must be an integer")
    if bootstrap_samples < 0:
        raise ValueError("bootstrap_samples must be non-negative")
    if (
        not isinstance(confidence_level, Decimal)
        or not confidence_level.is_finite()
        or not 0 < confidence_level < 1
    ):
        raise ValueError("confidence_level must be a Decimal between 0 and 1")
    if isinstance(random_seed, bool) or not isinstance(random_seed, int):
        raise ValueError("random_seed must be an integer")

    outcomes = [trade.net_profit_points for trade in result.trades]
    if not outcomes:
        return PerformanceMetrics(
            trade_count=0,
            win_rate=None,
            expectancy_points=None,
            median_net_points=None,
            profit_factor=None,
            max_drawdown_points=None,
            trade_sharpe=None,
            bootstrap_expectancy_ci=None,
        )

    count = len(outcomes)
    wins = [value for value in outcomes if value > 0]
    losses = [value for value in outcomes if value < 0]
    expectancy = sum(outcomes, Decimal("0")) / Decimal(count)
    ordered = sorted(outcomes)
    middle = count // 2
    median = (
        ordered[middle]
        if count % 2
        else (ordered[middle - 1] + ordered[middle]) / Decimal("2")
    )
    gross_wins = sum(wins, Decimal("0"))
    gross_losses = -sum(losses, Decimal("0"))
    profit_factor = gross_wins / gross_losses if gross_losses > 0 else None
    equity = Decimal("0")
    peak = Decimal("0")
    max_drawdown = Decimal("0")
    for outcome in outcomes:
        equity += outcome
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)

    standard_deviation = _sample_standard_deviation(outcomes)
    trade_sharpe = (
        float(expectancy / standard_deviation)
        if standard_deviation is not None and standard_deviation > 0
        else None
    )
    interval = (
        _bootstrap_interval(
            outcomes,
            bootstrap_samples,
            confidence_level,
            random_seed,
        )
        if bootstrap_samples > 0
        else None
    )
    return PerformanceMetrics(
        trade_count=count,
        win_rate=Decimal(len(wins)) / Decimal(count),
        expectancy_points=expectancy,
        median_net_points=median,
        profit_factor=profit_factor,
        max_drawdown_points=max_drawdown,
        trade_sharpe=trade_sharpe,
        bootstrap_expectancy_ci=interval,
    )


def evaluate_walk_forward(
    bars: Sequence[Bar],
    config: BacktestConfig,
    *,
    train_size: int,
    validation_size: int,
    step_size: int | None = None,
    purge_bars: int = 0,
    embargo_bars: int = 0,
    regime_eligible: Sequence[bool] | None = None,
) -> tuple[WalkForwardRun, ...]:
    """Replay fixed strategy settings in sequential out-of-sample windows.

    Prior bars are replayed as indicator warm-up only. Trades are enabled at
    the validation boundary. This function does not fit parameters on training
    data: callers must freeze settings before evaluation. Any regime flags
    must also be computed without future information.
    """
    if regime_eligible is not None and len(regime_eligible) != len(bars):
        raise ValueError("regime_eligible must align exactly with bars")
    if regime_eligible is not None and any(
        not isinstance(value, bool) for value in regime_eligible
    ):
        raise ValueError("regime_eligible values must be booleans")
    folds = create_walk_forward_folds(
        observation_count=len(bars),
        train_size=train_size,
        validation_size=validation_size,
        step_size=step_size,
        purge_bars=purge_bars,
        embargo_bars=embargo_bars,
    )
    if not folds:
        raise ValueError("not enough observations for a walk-forward validation fold")
    runs: list[WalkForwardRun] = []
    for fold in folds:
        context_start = max(0, fold.train_end - config.bollinger_period)
        fold_bars = bars[context_start : fold.validation_end]
        fold_regime = (
            regime_eligible[context_start : fold.validation_end]
            if regime_eligible is not None
            else None
        )
        result = replay_bars(
            fold_bars,
            fold_regime,
            config,
            trade_start_epoch_ms=bars[fold.validation_start].close_epoch_ms,
        )
        runs.append(
            WalkForwardRun(
                fold=fold,
                result=result,
                metrics=calculate_performance_metrics(result),
            )
        )
    return tuple(runs)


def stress_cost_models(
    config: BacktestConfig,
    multipliers: Sequence[Decimal] = (
        Decimal("1"),
        Decimal("1.5"),
        Decimal("2"),
    ),
) -> tuple[tuple[Decimal, BacktestConfig], ...]:
    """Return config variants with all configured execution costs stressed."""
    if not isinstance(config, BacktestConfig):
        raise ValueError("config must be BacktestConfig")
    if not multipliers:
        raise ValueError("at least one cost multiplier is required")
    variants: list[tuple[Decimal, BacktestConfig]] = []
    for multiplier in multipliers:
        if (
            not isinstance(multiplier, Decimal)
            or not multiplier.is_finite()
            or multiplier <= 0
        ):
            raise ValueError("cost multipliers must be finite positive Decimals")
        model = config.cost_model
        stressed = CostModel(
            spread_points=model.spread_points * multiplier,
            slippage_points=model.slippage_points * multiplier,
            commission_points=model.commission_points * multiplier,
        )
        variants.append((multiplier, replace(config, cost_model=stressed)))
    return tuple(variants)


def create_robustness_scenarios(
    config: BacktestConfig,
) -> tuple[RobustnessScenario, ...]:
    """Create predeclared one-factor parameter and delay perturbations.

    Each scenario changes exactly one parameter family versus the baseline.
    The output is for sensitivity analysis only; it must not be used to select
    a "best" configuration on validation or final-test data.
    """
    if not isinstance(config, BacktestConfig):
        raise ValueError("config must be BacktestConfig")
    scenarios = [RobustnessScenario("baseline", config)]

    for label, factor in (
        ("period_minus_10pct", Decimal("0.9")),
        ("period_plus_10pct", Decimal("1.1")),
    ):
        perturbed_period = int(
            (Decimal(config.bollinger_period) * factor).quantize(
                Decimal("1"),
                rounding=ROUND_HALF_UP,
            )
        )
        perturbed_period = max(2, perturbed_period)
        if perturbed_period != config.bollinger_period:
            scenarios.append(
                RobustnessScenario(
                    label,
                    replace(config, bollinger_period=perturbed_period),
                )
            )

    for label, factor in (
        ("band_width_minus_10pct", Decimal("0.9")),
        ("band_width_plus_10pct", Decimal("1.1")),
    ):
        scenarios.append(
            RobustnessScenario(
                label,
                replace(
                    config,
                    bollinger_multiplier=config.bollinger_multiplier * factor,
                ),
            )
        )

    for label, factor in (
        ("thresholds_minus_10pct", Decimal("0.9")),
        ("thresholds_plus_10pct", Decimal("1.1")),
    ):
        scenarios.append(
            RobustnessScenario(
                label,
                replace(
                    config,
                    entry_z_score=config.entry_z_score * factor,
                    stop_z_score=config.stop_z_score * factor,
                ),
            )
        )

    scenarios.append(
        RobustnessScenario(
            "alternate_standard_deviation",
            replace(config, bollinger_ddof=1 - config.bollinger_ddof),
        )
    )
    for delay_ms in (1_000, 2_000):
        if delay_ms != config.entry_delay_ms:
            scenarios.append(
                RobustnessScenario(
                    f"entry_delay_{delay_ms}ms",
                    replace(config, entry_delay_ms=delay_ms),
                )
            )
    return tuple(scenarios)


def summarize_walk_forward_runs(
    runs: Sequence[WalkForwardRun],
) -> WalkForwardSummary:
    """Summarize folds without dropping no-trade or incomplete windows."""
    if any(not isinstance(run, WalkForwardRun) for run in runs):
        raise ValueError("runs must contain only WalkForwardRun values")
    outcomes = [
        run.result.net_profit_points for run in runs if run.metrics.trade_count > 0
    ]
    positive_windows = sum(value > 0 for value in outcomes)
    ordered = sorted(outcomes)
    if not ordered:
        median = None
        worst = None
        positive_fraction = None
    else:
        middle = len(ordered) // 2
        median = (
            ordered[middle]
            if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / Decimal("2")
        )
        worst = ordered[0]
        positive_fraction = Decimal(positive_windows) / Decimal(len(ordered))
    incomplete_windows = sum(
        run.result.unclosed_position_side is not None
        or run.result.pending_entry_side is not None
        for run in runs
    )
    return WalkForwardSummary(
        fold_count=len(runs),
        windows_with_trades=len(outcomes),
        positive_windows=positive_windows,
        positive_window_fraction=positive_fraction,
        median_net_profit_points=median,
        worst_net_profit_points=worst,
        incomplete_windows=incomplete_windows,
    )


def _sample_standard_deviation(values: Sequence[Decimal]) -> Decimal | None:
    if len(values) < 2:
        return None
    mean = sum(values, Decimal("0")) / Decimal(len(values))
    variance = sum(((value - mean) ** 2 for value in values), Decimal("0")) / Decimal(
        len(values) - 1
    )
    return variance.sqrt()


def _bootstrap_interval(
    outcomes: Sequence[Decimal],
    samples: int,
    confidence_level: Decimal,
    seed: int,
) -> tuple[Decimal, Decimal]:
    generator = random.Random(seed)
    count = len(outcomes)
    means = sorted(
        sum(
            (outcomes[generator.randrange(count)] for _ in range(count)),
            Decimal("0"),
        )
        / Decimal(count)
        for _ in range(samples)
    )
    tail = (Decimal("1") - confidence_level) / Decimal("2")
    lower_index = int(tail * Decimal(samples - 1))
    upper_index = int((Decimal("1") - tail) * Decimal(samples - 1))
    return means[lower_index], means[upper_index]
