"""Synthetic and shuffled controls for gate and expectancy studies."""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from meanbb.backtest import (
    BacktestConfig,
    calculate_performance_metrics,
    replay_bars,
)
from meanbb.data import Bar
from meanbb.research.mean_reversion import MeanReversionConfig
from meanbb.research.regime_gate import evaluate_regime_gate

DEFAULT_OU_HALF_LIVES_SECONDS = (Decimal("30"), Decimal("120"))


@dataclass(frozen=True, slots=True)
class ControlArm:
    """One replayed series with its gate and descriptive metrics."""

    name: str
    trade_count: int
    expectancy_points: Decimal | None
    profit_factor: Decimal | None
    candidate_entry_bars: int
    eligible_entry_bars: int


@dataclass(frozen=True, slots=True)
class ShuffleNull:
    """Distribution of shuffled-return expectancy outcomes."""

    shuffle_count: int
    trade_count: int
    expectancy_min_points: Decimal | None
    expectancy_median_points: Decimal | None
    expectancy_max_points: Decimal | None


@dataclass(frozen=True, slots=True)
class ControlStudy:
    """Observed series beside synthetic and shuffled controls."""

    symbol: str
    bar_count: int
    interval_ms: int
    seed: int
    gate_enabled: bool
    arms: tuple[ControlArm, ...]
    shuffle_null: ShuffleNull
    observed_expectancy_percentile: Decimal | None


def simulate_ou_bars(
    *,
    count: int,
    half_life_seconds: Decimal,
    start_price: Decimal,
    stationary_std_points: Decimal,
    seed: int,
    symbol: str = "CONTROL",
    interval_ms: int = 1_000,
    first_open_epoch_ms: int = 0,
) -> tuple[Bar, ...]:
    """Simulate a discrete OU process on a fixed one-bar grid.

    ``stationary_std_points`` is the long-run standard deviation of closes
    around ``start_price`` and ``half_life_seconds`` the mean-reversion time.
    The seeded process is deterministic for the same inputs, and every bar is
    closed with a single tick and no gap.
    """
    _require_positive_int(count, "count")
    _require_positive_int(interval_ms, "interval_ms")
    _require_int(seed, "seed")
    _require_int(first_open_epoch_ms, "first_open_epoch_ms", minimum=0)
    start = _require_positive_decimal(start_price, "start_price")
    standard_deviation = _require_positive_decimal(
        stationary_std_points, "stationary_std_points"
    )
    half_life = _require_positive_decimal(half_life_seconds, "half_life_seconds")
    interval_seconds = Decimal(interval_ms) / Decimal(1_000)
    decay = math.exp(-math.log(2) * float(interval_seconds / half_life))
    phi = Decimal(str(decay))
    innovation = standard_deviation * (Decimal("1") - phi * phi).sqrt()
    generator = random.Random(seed)
    closes: list[Decimal] = [start]
    previous = start
    for _ in range(count - 1):
        shock = Decimal(str(generator.gauss(0.0, 1.0)))
        previous = start + phi * (previous - start) + innovation * shock
        if previous <= 0:
            raise ValueError("simulated OU close became non-positive")
        closes.append(previous)
    return _series_bars(
        closes,
        symbol=symbol,
        interval_ms=interval_ms,
        first_open_epoch_ms=first_open_epoch_ms,
    )


def simulate_random_walk_bars(
    *,
    count: int,
    start_price: Decimal,
    step_std_points: Decimal,
    seed: int,
    symbol: str = "CONTROL",
    interval_ms: int = 1_000,
    first_open_epoch_ms: int = 0,
) -> tuple[Bar, ...]:
    """Simulate a seeded zero-drift Gaussian random walk."""
    _require_positive_int(count, "count")
    _require_positive_int(interval_ms, "interval_ms")
    _require_int(seed, "seed")
    _require_int(first_open_epoch_ms, "first_open_epoch_ms", minimum=0)
    start = _require_positive_decimal(start_price, "start_price")
    step = _require_positive_decimal(step_std_points, "step_std_points")
    generator = random.Random(seed)
    closes: list[Decimal] = [start]
    previous = start
    for _ in range(count - 1):
        previous += step * Decimal(str(generator.gauss(0.0, 1.0)))
        if previous <= 0:
            raise ValueError("simulated random-walk close became non-positive")
        closes.append(previous)
    return _series_bars(
        closes,
        symbol=symbol,
        interval_ms=interval_ms,
        first_open_epoch_ms=first_open_epoch_ms,
    )


def shuffle_returns(bars: Sequence[Bar], *, seed: int) -> tuple[Bar, ...]:
    """Permute observed close-to-close returns while keeping the time grid.

    Close levels are rebuilt from the shuffled returns, so the shuffled series
    keeps the observed return magnitudes (up to Decimal precision) without
    their order. Timestamps, interval, tick counts, and gap flags are copied
    from the source bars.
    """
    if len(bars) < 2:
        raise ValueError("at least two bars are required to shuffle returns")
    if any(not isinstance(bar, Bar) or not bar.is_closed for bar in bars):
        raise ValueError("shuffle controls require immutable closed Bar values")
    _require_int(seed, "seed")
    closes = [bar.close for bar in bars]
    if any(close <= 0 for close in closes):
        raise ValueError("shuffle controls require positive closes")
    returns = [closes[index] / closes[index - 1] for index in range(1, len(closes))]
    random.Random(seed).shuffle(returns)
    rebuilt: list[Bar] = []
    previous = closes[0]
    for index, (source, ratio) in enumerate(
        zip(bars, [Decimal("1"), *returns], strict=True)
    ):
        close = previous if index == 0 else previous * ratio
        open_price = source.open if index == 0 else previous
        rebuilt.append(
            _bar(
                symbol=source.symbol,
                interval_ms=source.interval_ms,
                open_epoch_ms=source.open_epoch_ms,
                close_epoch_ms=source.close_epoch_ms,
                open_price=open_price,
                close_price=close,
                tick_count=source.tick_count,
                first_tick_epoch_ms=source.first_tick_epoch_ms,
                last_tick_epoch_ms=source.last_tick_epoch_ms,
                gap_before_bars=source.gap_before_bars,
            )
        )
        previous = close
    return tuple(rebuilt)


def run_control_study(
    bars: Sequence[Bar],
    *,
    config: BacktestConfig | None = None,
    gate_config: MeanReversionConfig | None = None,
    gate_enabled: bool = True,
    half_lives_seconds: Sequence[Decimal] = DEFAULT_OU_HALF_LIVES_SECONDS,
    shuffles: int = 20,
    seed: int = 0,
) -> ControlStudy:
    """Replay the observed series and predeclared synthetic controls.

    The OU arms use the observed closes' sample standard deviation as their
    stationary scale, and the shuffled arm permutes observed returns while
    preserving the time grid. Every arm reuses the same strategy settings, so
    differences come only from the price process. With ``gate_enabled`` (the
    default) every arm also reuses the gate settings and only eligible
    crossings are replayed; with ``gate_enabled=False`` the gate is still
    evaluated for its candidate and eligible counts, but replay entries are
    not filtered, so arms can trade even when the gate blocks every crossing.
    The observed expectancy percentile is the share of shuffled expectancies
    at or below the observed one; it is a descriptive rank, not a significance
    test, and it cannot prove an edge or a profitable strategy.
    """
    if not bars:
        raise ValueError("control study requires bars")
    if any(not isinstance(bar, Bar) or not bar.is_closed for bar in bars):
        raise ValueError("control study requires immutable closed Bar values")
    if len(bars) < 3:
        raise ValueError("control study requires at least three bars")
    if config is None:
        config = BacktestConfig()
    if not isinstance(config, BacktestConfig):
        raise ValueError("config must be BacktestConfig")
    if gate_config is None:
        gate_config = MeanReversionConfig()
    if not isinstance(gate_config, MeanReversionConfig):
        raise ValueError("gate_config must be MeanReversionConfig")
    if not isinstance(gate_enabled, bool):
        raise ValueError("gate_enabled must be a bool")
    _require_positive_int(shuffles, "shuffles")
    _require_int(seed, "seed")
    if not half_lives_seconds:
        raise ValueError("at least one OU half-life is required")
    half_lives = tuple(
        _require_positive_decimal(value, "half_life_seconds")
        for value in half_lives_seconds
    )

    observed = tuple(bars)
    closes = [bar.close for bar in observed]
    standard_deviation = _sample_standard_deviation(closes)
    if standard_deviation is None or standard_deviation <= 0:
        raise ValueError("control study requires variation in observed closes")
    changes = [
        second - first for first, second in zip(closes, closes[1:], strict=False)
    ]
    step_standard_deviation = _sample_standard_deviation(changes) or standard_deviation
    first_bar = observed[0]
    symbol = first_bar.symbol
    interval_ms = first_bar.interval_ms
    first_open_epoch_ms = first_bar.open_epoch_ms

    series: list[tuple[str, tuple[Bar, ...]]] = [("observed", observed)]
    for half_life in half_lives:
        series.append(
            (
                f"ou_half_life_{half_life}s",
                simulate_ou_bars(
                    count=len(observed),
                    half_life_seconds=half_life,
                    start_price=closes[0],
                    stationary_std_points=standard_deviation,
                    seed=seed,
                    symbol=symbol,
                    interval_ms=interval_ms,
                    first_open_epoch_ms=first_open_epoch_ms,
                ),
            )
        )
    series.append(
        (
            "random_walk",
            simulate_random_walk_bars(
                count=len(observed),
                start_price=closes[0],
                step_std_points=step_standard_deviation,
                seed=seed,
                symbol=symbol,
                interval_ms=interval_ms,
                first_open_epoch_ms=first_open_epoch_ms,
            ),
        )
    )
    arms = tuple(
        _arm(
            name,
            arm_bars,
            config=config,
            gate_config=gate_config,
            gate_enabled=gate_enabled,
        )
        for name, arm_bars in series
    )

    shuffle_expectancies: list[Decimal] = []
    shuffle_trade_count = 0
    for index in range(shuffles):
        shuffled = shuffle_returns(observed, seed=seed + index + 1)
        arm = _arm(
            f"shuffled_{index}",
            shuffled,
            config=config,
            gate_config=gate_config,
            gate_enabled=gate_enabled,
        )
        shuffle_trade_count += arm.trade_count
        if arm.expectancy_points is not None:
            shuffle_expectancies.append(arm.expectancy_points)

    observed_expectancy = arms[0].expectancy_points
    percentile = None
    if observed_expectancy is not None and shuffle_expectancies:
        at_or_below = sum(
            1 for value in shuffle_expectancies if value <= observed_expectancy
        )
        percentile = Decimal(at_or_below) / Decimal(len(shuffle_expectancies))

    return ControlStudy(
        symbol=symbol,
        bar_count=len(observed),
        interval_ms=interval_ms,
        seed=seed,
        gate_enabled=gate_enabled,
        arms=arms,
        shuffle_null=ShuffleNull(
            shuffle_count=shuffles,
            trade_count=shuffle_trade_count,
            expectancy_min_points=(
                min(shuffle_expectancies) if shuffle_expectancies else None
            ),
            expectancy_median_points=_median(shuffle_expectancies),
            expectancy_max_points=(
                max(shuffle_expectancies) if shuffle_expectancies else None
            ),
        ),
        observed_expectancy_percentile=percentile,
    )


def _arm(
    name: str,
    arm_bars: Sequence[Bar],
    *,
    config: BacktestConfig,
    gate_config: MeanReversionConfig,
    gate_enabled: bool,
) -> ControlArm:
    gate = evaluate_regime_gate(
        arm_bars,
        config=gate_config,
        bollinger_period=config.bollinger_period,
        bollinger_multiplier=config.bollinger_multiplier,
        bollinger_ddof=config.bollinger_ddof,
        entry_z_score=config.entry_z_score,
    )
    result = replay_bars(arm_bars, gate.flags if gate_enabled else None, config)
    metrics = calculate_performance_metrics(result, bootstrap_samples=0)
    return ControlArm(
        name=name,
        trade_count=metrics.trade_count,
        expectancy_points=metrics.expectancy_points,
        profit_factor=metrics.profit_factor,
        candidate_entry_bars=len(gate.candidate_bars),
        eligible_entry_bars=len(gate.eligible_bars),
    )


def _series_bars(
    closes: Sequence[Decimal],
    *,
    symbol: str,
    interval_ms: int,
    first_open_epoch_ms: int,
) -> tuple[Bar, ...]:
    bars: list[Bar] = []
    previous = closes[0]
    for index, close in enumerate(closes):
        open_epoch_ms = first_open_epoch_ms + index * interval_ms
        bars.append(
            _bar(
                symbol=symbol,
                interval_ms=interval_ms,
                open_epoch_ms=open_epoch_ms,
                close_epoch_ms=open_epoch_ms + interval_ms,
                open_price=previous,
                close_price=close,
                tick_count=1,
                first_tick_epoch_ms=open_epoch_ms,
                last_tick_epoch_ms=open_epoch_ms,
                gap_before_bars=0,
            )
        )
        previous = close
    return tuple(bars)


def _bar(
    *,
    symbol: str,
    interval_ms: int,
    open_epoch_ms: int,
    close_epoch_ms: int,
    open_price: Decimal,
    close_price: Decimal,
    tick_count: int,
    first_tick_epoch_ms: int,
    last_tick_epoch_ms: int,
    gap_before_bars: int,
) -> Bar:
    return Bar(
        symbol=symbol,
        interval_ms=interval_ms,
        open_epoch_ms=open_epoch_ms,
        close_epoch_ms=close_epoch_ms,
        open=open_price,
        high=max(open_price, close_price),
        low=min(open_price, close_price),
        close=close_price,
        tick_count=tick_count,
        first_tick_epoch_ms=first_tick_epoch_ms,
        last_tick_epoch_ms=last_tick_epoch_ms,
        gap_before_bars=gap_before_bars,
    )


def _median(values: Sequence[Decimal]) -> Decimal | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / Decimal("2")


def _sample_standard_deviation(values: Sequence[Decimal]) -> Decimal | None:
    if len(values) < 2:
        return None
    mean = sum(values, Decimal("0")) / Decimal(len(values))
    variance = sum(((value - mean) ** 2 for value in values), Decimal("0")) / Decimal(
        len(values) - 1
    )
    return variance.sqrt()


def _require_positive_int(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _require_int(value: object, name: str, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")


def _require_positive_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ValueError(f"{name} must be a finite positive Decimal")
    return value
