"""A deterministic bar replay engine with conservative proxy fills."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from meanbb.data import Bar
from meanbb.indicators import calculate_bollinger
from meanbb.strategy import Position, PositionSide
from meanbb.strategy.signals import evaluate_signal


@dataclass(frozen=True, slots=True)
class CostModel:
    """Spread and slippage cost expressed in absolute instrument points."""

    spread_points: Decimal = Decimal("0")
    slippage_points: Decimal = Decimal("0")
    commission_points: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        for name, value in (
            ("spread_points", self.spread_points),
            ("slippage_points", self.slippage_points),
            ("commission_points", self.commission_points),
        ):
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite non-negative Decimal")


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Research replay settings."""

    bollinger_period: int = 20
    bollinger_multiplier: Decimal = Decimal("2")
    bollinger_ddof: int = 0
    entry_z_score: Decimal = Decimal("2")
    stop_z_score: Decimal = Decimal("3.5")
    max_holding_ms: int = 300_000
    entry_delay_ms: int = 1_000
    cost_model: CostModel = CostModel()

    def __post_init__(self) -> None:
        if (
            isinstance(self.bollinger_period, bool)
            or not isinstance(self.bollinger_period, int)
            or self.bollinger_period < 2
        ):
            raise ValueError("bollinger_period must be an integer of at least 2")
        if (
            isinstance(self.bollinger_ddof, bool)
            or not isinstance(self.bollinger_ddof, int)
            or self.bollinger_ddof not in (0, 1)
        ):
            raise ValueError("bollinger_ddof must be 0 or 1")
        for name, value in (
            ("bollinger_multiplier", self.bollinger_multiplier),
            ("entry_z_score", self.entry_z_score),
            ("stop_z_score", self.stop_z_score),
        ):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{name} must be a finite positive Decimal")
        if self.entry_z_score >= self.stop_z_score:
            raise ValueError("stop_z_score must be greater than entry_z_score")
        for name, value, minimum in (
            ("max_holding_ms", self.max_holding_ms, 1),
            ("entry_delay_ms", self.entry_delay_ms, 0),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(
                    f"{name} must be an integer greater than or equal to {minimum}"
                )
        if not isinstance(self.cost_model, CostModel):
            raise ValueError("cost_model must be CostModel")


@dataclass(frozen=True, slots=True)
class Fill:
    """One modeled fill."""

    epoch_ms: int
    price: Decimal
    gross_cost_points: Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    """One complete research trade."""

    side: PositionSide
    entry: Fill
    exit: Fill
    reason: str
    gross_profit_points: Decimal
    net_profit_points: Decimal


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """Cost-aware replay summary."""

    trades: tuple[Trade, ...]
    gross_profit_points: Decimal
    net_profit_points: Decimal
    total_spread_points: Decimal
    total_slippage_points: Decimal
    total_commission_points: Decimal
    skipped_signals: int
    unclosed_position_side: PositionSide | None
    unclosed_entry_fill: Fill | None
    pending_entry_side: PositionSide | None


def replay_bars(
    bars: Sequence[Bar],
    regime_eligible: Sequence[bool] | None = None,
    config: BacktestConfig = BacktestConfig(),
    trade_start_epoch_ms: int | None = None,
) -> BacktestResult:
    """Replay bars chronologically and only evaluate completed bars.

    Entry and exit fills occur on the first bar whose close time is at or
    after ``signal close + entry_delay_ms``, so neither fill uses the signal
    bar's close. Only one pending entry and one pending exit are represented;
    later signals for the same open position are ignored until that fill.
    Spread, slippage, and commission are reported separately and deducted
    from net P&L. This engine does not claim fill availability or
    historical profitability.
    """
    if not isinstance(config, BacktestConfig):
        raise ValueError("config must be BacktestConfig")
    if trade_start_epoch_ms is not None and (
        isinstance(trade_start_epoch_ms, bool)
        or not isinstance(trade_start_epoch_ms, int)
        or trade_start_epoch_ms < 0
    ):
        raise ValueError("trade_start_epoch_ms must be a non-negative integer")
    if regime_eligible is not None:
        if len(regime_eligible) != len(bars):
            raise ValueError("regime_eligible must align exactly with bars")
        if any(not isinstance(value, bool) for value in regime_eligible):
            raise ValueError("regime_eligible values must be booleans")

    closes: list[Decimal] = []
    previous_bands = None
    position: Position | None = None
    entry_pending: tuple[PositionSide, int] | None = None
    exit_pending: tuple[PositionSide, int, str] | None = None
    open_entry_fill: Fill | None = None
    trades: list[Trade] = []
    skipped_signals = 0
    total_spread = Decimal("0")
    total_slippage = Decimal("0")
    total_commission = Decimal("0")

    for index, bar in enumerate(bars):
        if not isinstance(bar, Bar) or not bar.is_closed:
            raise ValueError("every replay bar must be an immutable closed Bar")
        if index > 0 and bar.close_epoch_ms <= bars[index - 1].close_epoch_ms:
            raise ValueError("bars must be strictly chronological")
        if bar.gap_before_bars > 0:
            raise ValueError(
                "gap before replay bar requires an explicit data-quality policy"
            )
        closes.append(bar.close)

        if entry_pending is not None:
            side, signal_epoch_ms = entry_pending
            earliest_fill_epoch_ms = signal_epoch_ms + config.entry_delay_ms
            if bar.close_epoch_ms >= earliest_fill_epoch_ms:
                entry = _entry_fill(bar, side, config.cost_model)
                position = Position(side, entry_epoch_ms(entry.epoch_ms))
                open_entry_fill = entry
                entry_pending = None
                total_spread += config.cost_model.spread_points
                total_slippage += config.cost_model.slippage_points
                total_commission += config.cost_model.commission_points

        if exit_pending is not None:
            side, signal_epoch_ms, reason = exit_pending
            if bar.close_epoch_ms >= signal_epoch_ms + config.entry_delay_ms:
                if position is None or open_entry_fill is None:
                    raise RuntimeError("pending exit lacks an open position")
                exit_fill = _exit_fill(bar, side, config.cost_model)
                gross_profit = _profit_points(
                    side,
                    open_entry_fill.price,
                    exit_fill.price,
                )
                entry_cost = open_entry_fill.gross_cost_points
                exit_cost = exit_fill.gross_cost_points
                net_profit = gross_profit - entry_cost - exit_cost
                trades.append(
                    Trade(
                        side=side,
                        entry=open_entry_fill,
                        exit=exit_fill,
                        reason=reason,
                        gross_profit_points=gross_profit,
                        net_profit_points=net_profit,
                    )
                )
                total_spread += config.cost_model.spread_points
                total_slippage += config.cost_model.slippage_points
                total_commission += config.cost_model.commission_points
                position = None
                open_entry_fill = None
                exit_pending = None

        bands = calculate_bollinger(
            closes,
            period=config.bollinger_period,
            multiplier=config.bollinger_multiplier,
            ddof=config.bollinger_ddof,
        )
        if bands is None:
            continue

        if (
            trade_start_epoch_ms is not None
            and bar.close_epoch_ms < trade_start_epoch_ms
        ):
            previous_bands = bands
            continue

        regime_eligible_now = (
            True if regime_eligible is None else regime_eligible[index]
        )
        signal = evaluate_signal(
            bar_close_epoch_ms=bar.close_epoch_ms,
            bar_is_closed=True,
            previous_z_score=previous_bands.z_score
            if previous_bands is not None
            else None,
            current_z_score=(
                bands.z_score if bands.z_score is not None else Decimal("0")
            ),
            current_close=bar.close,
            current_mean=bands.mean,
            regime_eligible=regime_eligible_now,
            data_quality_healthy=bar.gap_before_bars == 0,
            enabled=True,
            position=position,
            entry_z_score=config.entry_z_score,
            stop_z_score=config.stop_z_score,
            max_holding_ms=config.max_holding_ms,
        )
        previous_bands = bands

        if signal.action.value.startswith("enter_") and position is None:
            if entry_pending is not None:
                skipped_signals += 1
                continue
            side = (
                PositionSide.LONG
                if signal.action.value == "enter_long"
                else PositionSide.SHORT
            )
            entry_pending = (side, bar.close_epoch_ms)
            continue

        if position is not None and signal.action.value.startswith("exit_"):
            if exit_pending is None:
                exit_pending = (
                    position.side,
                    bar.close_epoch_ms,
                    signal.reason,
                )

    gross_profit = sum(
        (trade.gross_profit_points for trade in trades),
        Decimal("0"),
    )
    net_profit = sum(
        (trade.net_profit_points for trade in trades),
        Decimal("0"),
    )
    return BacktestResult(
        trades=tuple(trades),
        gross_profit_points=gross_profit,
        net_profit_points=net_profit,
        total_spread_points=total_spread,
        total_slippage_points=total_slippage,
        total_commission_points=total_commission,
        skipped_signals=skipped_signals,
        unclosed_position_side=position.side if position is not None else None,
        unclosed_entry_fill=open_entry_fill,
        pending_entry_side=entry_pending[0] if entry_pending is not None else None,
    )


def entry_epoch_ms(epoch_ms: int) -> int:
    """Expose the modeled fill timestamp to Position state."""
    return epoch_ms


def _entry_fill(bar: Bar, side: PositionSide, cost: CostModel) -> Fill:
    midpoint = bar.close
    if side is PositionSide.LONG:
        price = midpoint + cost.spread_points / Decimal("2") + cost.slippage_points
    else:
        price = midpoint - cost.spread_points / Decimal("2") - cost.slippage_points
    cost_points = (
        cost.spread_points / Decimal("2")
        + cost.slippage_points
        + cost.commission_points
    )
    return Fill(bar.close_epoch_ms, price, cost_points)


def _exit_fill(bar: Bar, side: PositionSide, cost: CostModel) -> Fill:
    midpoint = bar.close
    if side is PositionSide.LONG:
        price = midpoint - cost.spread_points / Decimal("2") - cost.slippage_points
    else:
        price = midpoint + cost.spread_points / Decimal("2") + cost.slippage_points
    cost_points = (
        cost.spread_points / Decimal("2")
        + cost.slippage_points
        + cost.commission_points
    )
    return Fill(bar.close_epoch_ms, price, cost_points)


def _profit_points(side: PositionSide, entry: Decimal, exit: Decimal) -> Decimal:
    return exit - entry if side is PositionSide.LONG else entry - exit
