"""Command-line entry point for the research scaffold."""

import argparse
import asyncio
import hashlib
import json
import os
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from meanbb import __version__
from meanbb.backtest import (
    BacktestConfig,
    CostModel,
    calculate_performance_metrics,
    create_robustness_scenarios,
    evaluate_walk_forward,
    replay_bars,
    stress_cost_models,
    summarize_walk_forward_runs,
)
from meanbb.data import (
    aggregate_ticks,
    audit_bars,
    compute_spread_stats,
    fill_bar_gaps,
    load_bars_csv,
    load_ticks_csv,
    write_bars_csv,
    write_ticks_csv,
)
from meanbb.data.bars import Bar
from meanbb.providers import mt5 as mt5_provider
from meanbb.providers.deriv import (
    MAX_TICK_COUNT,
    DerivApiError,
    get_account_active_symbols,
    get_active_symbols,
    get_tick_history,
)
from meanbb.providers.history import get_historical_ticks
from meanbb.research import (
    MeanReversionConfig,
    RegimeGateReport,
    evaluate_regime_gate,
    run_control_study,
)


def main() -> None:
    _load_env_file()
    parser = argparse.ArgumentParser(
        prog="meanbb",
        description=(
            "Offline research tools; broker and trading features are not implemented."
        ),
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command")
    aggregate_parser = subparsers.add_parser(
        "aggregate-ticks",
        help="aggregate normalized tick CSV into closed-bar CSV",
    )
    aggregate_parser.add_argument("input", type=Path)
    aggregate_parser.add_argument("output", type=Path)
    aggregate_parser.add_argument("--symbol", required=True)
    aggregate_parser.add_argument("--interval-ms", type=int, default=1_000)
    backtest_parser = subparsers.add_parser(
        "backtest-bars",
        help="replay a closed-bar CSV and write a research-only JSON report",
    )
    backtest_parser.add_argument("input", type=Path)
    backtest_parser.add_argument("output", type=Path)
    backtest_parser.add_argument("--symbol", required=True)
    _add_strategy_arguments(backtest_parser)
    _add_regime_arguments(backtest_parser)
    validation_parser = subparsers.add_parser(
        "validate-bars",
        help="run fixed walk-forward and robustness diagnostics on bar CSV",
    )
    validation_parser.add_argument("input", type=Path)
    validation_parser.add_argument("output", type=Path)
    validation_parser.add_argument("--symbol", required=True)
    _add_strategy_arguments(validation_parser)
    _add_regime_arguments(validation_parser)
    validation_parser.add_argument("--train-size", type=int, required=True)
    validation_parser.add_argument("--validation-size", type=int, required=True)
    validation_parser.add_argument("--step-size", type=int)
    validation_parser.add_argument("--purge-bars", type=int, default=0)
    validation_parser.add_argument("--embargo-bars", type=int, default=0)
    control_parser = subparsers.add_parser(
        "control-suite",
        help="compare the gate and expectancy against synthetic controls",
    )
    control_parser.add_argument("input", type=Path)
    control_parser.add_argument("output", type=Path)
    control_parser.add_argument("--symbol", required=True)
    _add_strategy_arguments(control_parser)
    _add_regime_tuning_arguments(control_parser)
    control_parser.add_argument(
        "--no-regime-gate",
        action="store_true",
        help=(
            "replay every crossing without the gate, while still reporting "
            "what the gate would have allowed"
        ),
    )
    control_parser.add_argument("--shuffles", type=int, default=20)
    control_parser.add_argument("--seed", type=int, default=0)
    audit_parser = subparsers.add_parser(
        "inspect-bars",
        help="audit coverage and provenance of a closed-bar CSV",
    )
    audit_parser.add_argument("input", type=Path)
    audit_parser.add_argument("output", type=Path)
    audit_parser.add_argument("--symbol", required=True)
    symbols_parser = subparsers.add_parser(
        "deriv-symbols",
        help="list Deriv symbols (account-scoped when --token is provided)",
    )
    _add_deriv_app_id_argument(symbols_parser)
    symbols_parser.add_argument("--search")
    _add_deriv_token_argument(symbols_parser)
    fetch_parser = subparsers.add_parser(
        "fetch-deriv-ticks",
        help="fetch a bounded public Deriv tick-history batch to CSV",
    )
    fetch_parser.add_argument("output", type=Path)
    fetch_parser.add_argument("--symbol", required=True)
    _add_deriv_app_id_argument(fetch_parser)
    fetch_parser.add_argument("--count", type=int, default=MAX_TICK_COUNT)
    fetch_parser.add_argument("--start-epoch-seconds", type=int)
    fetch_parser.add_argument("--end-epoch-seconds", type=int)
    fetch_parser.add_argument("--timeout-seconds", type=float, default=15)
    history_parser = subparsers.add_parser(
        "fetch-deriv-history",
        help="fetch a bounded public Deriv tick-history range to CSV",
    )
    history_parser.add_argument("output", type=Path)
    history_parser.add_argument("--symbol", required=True)
    _add_deriv_app_id_argument(history_parser)
    history_parser.add_argument("--start-epoch-seconds", type=int, required=True)
    history_parser.add_argument("--end-epoch-seconds", type=int, required=True)
    history_parser.add_argument("--page-size", type=int, default=MAX_TICK_COUNT)
    history_parser.add_argument("--max-pages", type=int, default=1_000)
    history_parser.add_argument("--timeout-seconds", type=float, default=15)
    spread_parser = subparsers.add_parser(
        "spread-stats",
        help="summarize bid/ask spread distribution from tick CSV",
    )
    spread_parser.add_argument("input", type=Path)
    spread_parser.add_argument("output", type=Path)
    spread_parser.add_argument("--symbol", required=True)
    fill_parser = subparsers.add_parser(
        "fill-bar-gaps",
        help="insert forward-filled bars for missing intervals",
    )
    fill_parser.add_argument("input", type=Path)
    fill_parser.add_argument("output", type=Path)
    fill_parser.add_argument("--symbol", required=True)
    mt5_symbols_parser = subparsers.add_parser(
        "mt5-symbols",
        help="list symbols on the local MetaTrader 5 terminal",
    )
    mt5_symbols_parser.add_argument("--search")
    mt5_fetch_parser = subparsers.add_parser(
        "fetch-mt5-ticks",
        help="fetch historical ticks from the local MT5 terminal to CSV",
    )
    mt5_fetch_parser.add_argument("output", type=Path)
    mt5_fetch_parser.add_argument("--symbol", required=True)
    mt5_fetch_parser.add_argument("--start-epoch-seconds", type=int, required=True)
    mt5_fetch_parser.add_argument("--end-epoch-seconds", type=int, required=True)
    arguments = parser.parse_args()
    if arguments.command == "aggregate-ticks":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            if arguments.interval_ms <= 0:
                raise ValueError("interval-ms must be positive")
            ticks = load_ticks_csv(arguments.input)
            bars = aggregate_ticks(
                ticks,
                symbol=arguments.symbol,
                interval_ms=arguments.interval_ms,
            )
            count = write_bars_csv(arguments.output, bars)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote {count} closed bars to {arguments.output}")
    elif arguments.command == "backtest-bars":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            bars = load_bars_csv(arguments.input, symbol=arguments.symbol)
            config = BacktestConfig(
                bollinger_period=arguments.period,
                bollinger_multiplier=arguments.multiplier,
                bollinger_ddof=arguments.ddof,
                entry_z_score=arguments.entry_z,
                stop_z_score=arguments.stop_z,
                max_holding_ms=arguments.max_holding_ms,
                entry_delay_ms=arguments.entry_delay_ms,
                cost_model=CostModel(
                    spread_points=arguments.spread_points,
                    slippage_points=arguments.slippage_points,
                    commission_points=arguments.commission_points,
                ),
            )
            gate = _regime_gate(arguments, bars)
            result = replay_bars(
                bars,
                regime_eligible=gate.flags if gate is not None else None,
                config=config,
            )
            metrics = calculate_performance_metrics(result)
            report = {
                "status": "research_only",
                "profitability_claim": False,
                "symbol": arguments.symbol,
                "data_audit": _data_audit_report(arguments.input, bars),
                "bar_count": len(bars),
                "interval_ms": bars[0].interval_ms,
                "regime_gate": _regime_gate_report(gate),
                "config": {
                    "bollinger_period": config.bollinger_period,
                    "bollinger_multiplier": str(config.bollinger_multiplier),
                    "bollinger_ddof": config.bollinger_ddof,
                    "entry_z_score": str(config.entry_z_score),
                    "stop_z_score": str(config.stop_z_score),
                    "max_holding_ms": config.max_holding_ms,
                    "entry_delay_ms": config.entry_delay_ms,
                    "spread_points": str(config.cost_model.spread_points),
                    "slippage_points": str(config.cost_model.slippage_points),
                    "commission_points": str(config.cost_model.commission_points),
                },
                "performance": {
                    "trade_count": metrics.trade_count,
                    "win_rate": _decimal_or_none(metrics.win_rate),
                    "expectancy_points": _decimal_or_none(metrics.expectancy_points),
                    "median_net_points": _decimal_or_none(metrics.median_net_points),
                    "profit_factor": _decimal_or_none(metrics.profit_factor),
                    "max_drawdown_points": _decimal_or_none(
                        metrics.max_drawdown_points
                    ),
                    "trade_sharpe": metrics.trade_sharpe,
                    "bootstrap_expectancy_ci": (
                        [
                            _decimal_or_none(value)
                            for value in metrics.bootstrap_expectancy_ci
                        ]
                        if metrics.bootstrap_expectancy_ci is not None
                        else None
                    ),
                },
                "accounting": {
                    "gross_profit_points": str(result.gross_profit_points),
                    "net_profit_points": str(result.net_profit_points),
                    "spread_cost_points": str(result.total_spread_points),
                    "slippage_cost_points": str(result.total_slippage_points),
                    "commission_cost_points": str(result.total_commission_points),
                    "skipped_signals": result.skipped_signals,
                },
                "incomplete": {
                    "open_position_side": (
                        result.unclosed_position_side.value
                        if result.unclosed_position_side is not None
                        else None
                    ),
                    "open_entry_price": (
                        str(result.unclosed_entry_fill.price)
                        if result.unclosed_entry_fill is not None
                        else None
                    ),
                    "pending_entry_side": (
                        result.pending_entry_side.value
                        if result.pending_entry_side is not None
                        else None
                    ),
                },
                "trades": [
                    {
                        "side": trade.side.value,
                        "entry_epoch_ms": trade.entry.epoch_ms,
                        "entry_price": str(trade.entry.price),
                        "exit_epoch_ms": trade.exit.epoch_ms,
                        "exit_price": str(trade.exit.price),
                        "exit_reason": trade.reason,
                        "gross_profit_points": str(trade.gross_profit_points),
                        "net_profit_points": str(trade.net_profit_points),
                    }
                    for trade in result.trades
                ],
            }
            with arguments.output.open("w", encoding="utf-8") as destination:
                json.dump(report, destination, indent=2)
                destination.write("\n")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote research-only replay report to {arguments.output}")
    elif arguments.command == "validate-bars":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            bars = load_bars_csv(arguments.input, symbol=arguments.symbol)
            if any(bar.gap_before_bars for bar in bars):
                raise ValueError(
                    "walk-forward replay rejects bars with gaps until an explicit "
                    "gap policy exists"
                )
            config = _config_from_arguments(arguments)
            gate = _regime_gate(arguments, bars)
            scenarios = create_robustness_scenarios(config)
            scenario_reports = [
                _walk_forward_scenario(
                    bars,
                    name=scenario.name,
                    config=scenario.config,
                    regime_eligible=gate.flags if gate is not None else None,
                    train_size=arguments.train_size,
                    validation_size=arguments.validation_size,
                    step_size=arguments.step_size,
                    purge_bars=arguments.purge_bars,
                    embargo_bars=arguments.embargo_bars,
                )
                for scenario in scenarios
            ]
            cost_reports = [
                _walk_forward_scenario(
                    bars,
                    name=f"cost_{multiplier}x",
                    config=stressed_config,
                    regime_eligible=gate.flags if gate is not None else None,
                    train_size=arguments.train_size,
                    validation_size=arguments.validation_size,
                    step_size=arguments.step_size,
                    purge_bars=arguments.purge_bars,
                    embargo_bars=arguments.embargo_bars,
                )
                for multiplier, stressed_config in stress_cost_models(
                    config,
                    (Decimal("1.5"), Decimal("2")),
                )
            ]
            report = {
                "status": "research_only",
                "profitability_claim": False,
                "scenario_selection": "none; all scenarios are reported",
                "symbol": arguments.symbol,
                "data_audit": _data_audit_report(arguments.input, bars),
                "bar_count": len(bars),
                "interval_ms": bars[0].interval_ms,
                "regime_gate": _regime_gate_report(gate),
                "split": {
                    "train_size": arguments.train_size,
                    "validation_size": arguments.validation_size,
                    "step_size": arguments.step_size or arguments.validation_size,
                    "purge_bars": arguments.purge_bars,
                    "embargo_bars": arguments.embargo_bars,
                },
                "base_config": _config_report(config),
                "parameter_scenarios": scenario_reports,
                "cost_scenarios": cost_reports,
            }
            with arguments.output.open("w", encoding="utf-8") as destination:
                json.dump(report, destination, indent=2)
                destination.write("\n")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote research-only walk-forward report to {arguments.output}")
    elif arguments.command == "control-suite":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            bars = load_bars_csv(arguments.input, symbol=arguments.symbol)
            if any(bar.gap_before_bars for bar in bars):
                raise ValueError(
                    "control suite rejects bars with gaps until an explicit "
                    "gap policy exists"
                )
            config = _config_from_arguments(arguments)
            study = run_control_study(
                bars,
                config=config,
                gate_config=_gate_config_from_arguments(arguments),
                gate_enabled=not arguments.no_regime_gate,
                shuffles=arguments.shuffles,
                seed=arguments.seed,
            )
            null = study.shuffle_null
            report = {
                "status": "research_only",
                "profitability_claim": False,
                "symbol": arguments.symbol,
                "data_audit": _data_audit_report(arguments.input, bars),
                "bar_count": study.bar_count,
                "interval_ms": study.interval_ms,
                "seed": study.seed,
                "gate_enabled": study.gate_enabled,
                "base_config": _config_report(config),
                "arms": [
                    {
                        "name": arm.name,
                        "candidate_entry_bars": arm.candidate_entry_bars,
                        "eligible_entry_bars": arm.eligible_entry_bars,
                        "trade_count": arm.trade_count,
                        "expectancy_points": _decimal_or_none(arm.expectancy_points),
                        "profit_factor": _decimal_or_none(arm.profit_factor),
                    }
                    for arm in study.arms
                ],
                "shuffle_null": {
                    "shuffle_count": null.shuffle_count,
                    "trade_count": null.trade_count,
                    "expectancy_min_points": _decimal_or_none(
                        null.expectancy_min_points
                    ),
                    "expectancy_median_points": _decimal_or_none(
                        null.expectancy_median_points
                    ),
                    "expectancy_max_points": _decimal_or_none(
                        null.expectancy_max_points
                    ),
                },
                "observed_expectancy_percentile": _decimal_or_none(
                    study.observed_expectancy_percentile
                ),
                "limits": [
                    "synthetic OU arms are idealized, not observed markets",
                    "shuffled returns destroy serial dependence",
                    "the percentile is a descriptive rank, not a p-value",
                    "controls cannot prove an edge or a profitable strategy",
                    *(
                        [
                            "entries are not gate-filtered; eligible counts "
                            "show only what the gate would have allowed"
                        ]
                        if not study.gate_enabled
                        else []
                    ),
                ],
            }
            with arguments.output.open("w", encoding="utf-8") as destination:
                json.dump(report, destination, indent=2)
                destination.write("\n")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote research-only control study to {arguments.output}")
    elif arguments.command == "inspect-bars":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            bars = load_bars_csv(arguments.input, symbol=arguments.symbol)
            report = {
                "status": "data_quality_audit",
                "profitability_claim": False,
                "data_audit": _data_audit_report(arguments.input, bars),
            }
            with arguments.output.open("w", encoding="utf-8") as destination:
                json.dump(report, destination, indent=2)
                destination.write("\n")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote bar data audit to {arguments.output}")
    elif arguments.command == "deriv-symbols":
        try:
            if arguments.token:
                account, symbols = asyncio.run(
                    get_account_active_symbols(
                        arguments.app_id,
                        arguments.token,
                        search=arguments.search,
                    )
                )
                account_report: dict[str, object] = {
                    "loginid": account.loginid,
                    "is_virtual": account.is_virtual,
                    "currency": account.currency,
                    "balance": str(account.balance),
                }
                source = "Deriv authorized active_symbols API"
                account_specific = True
            else:
                account_report = {}
                symbols = asyncio.run(
                    get_active_symbols(
                        arguments.app_id,
                        search=arguments.search,
                    )
                )
                source = "Deriv public active_symbols API"
                account_specific = False
        except (DerivApiError, ValueError) as error:
            parser.error(str(error))
        print(
            json.dumps(
                {
                    "source": source,
                    "account_specific": account_specific,
                    "account": account_report,
                    "symbols": [
                        {
                            "symbol": item.symbol,
                            "display_name": item.display_name,
                            "market": item.market,
                            "market_display_name": item.market_display_name,
                            "subgroup": item.subgroup,
                            "subgroup_display_name": item.subgroup_display_name,
                            "exchange_is_open": item.exchange_is_open,
                            "is_trading_suspended": item.is_trading_suspended,
                            "pip": str(item.pip),
                        }
                        for item in symbols
                    ],
                },
                indent=2,
            )
        )
    elif arguments.command == "fetch-deriv-ticks":
        _validate_output_paths(parser, None, arguments.output)
        try:
            ticks = asyncio.run(
                get_tick_history(
                    arguments.app_id,
                    arguments.symbol,
                    count=arguments.count,
                    start_epoch_seconds=arguments.start_epoch_seconds,
                    end_epoch_seconds=arguments.end_epoch_seconds,
                    timeout_seconds=arguments.timeout_seconds,
                )
            )
            count = write_ticks_csv(arguments.output, ticks)
        except (DerivApiError, OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote {count} Deriv public ticks to {arguments.output}")
    elif arguments.command == "fetch-deriv-history":
        _validate_output_paths(parser, None, arguments.output)
        try:
            ticks = asyncio.run(
                get_historical_ticks(
                    arguments.app_id,
                    arguments.symbol,
                    start_epoch_seconds=arguments.start_epoch_seconds,
                    end_epoch_seconds=arguments.end_epoch_seconds,
                    page_size=arguments.page_size,
                    max_pages=arguments.max_pages,
                    timeout_seconds=arguments.timeout_seconds,
                )
            )
            count = write_ticks_csv(arguments.output, ticks)
        except (DerivApiError, OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote {count} Deriv historical ticks to {arguments.output}")
    elif arguments.command == "spread-stats":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            ticks = load_ticks_csv(arguments.input)
            stats = compute_spread_stats(ticks)
            report = {
                "status": "spread_analysis",
                "profitability_claim": False,
                "symbol": arguments.symbol,
                "tick_count": stats.tick_count,
                "ticks_with_quotes": stats.ticks_with_quotes,
                "spread_min": (
                    str(stats.min_spread) if stats.min_spread is not None else None
                ),
                "spread_median": (
                    str(stats.median_spread)
                    if stats.median_spread is not None
                    else None
                ),
                "spread_mean": (
                    str(stats.mean_spread) if stats.mean_spread is not None else None
                ),
                "spread_p90": (
                    str(stats.p90_spread) if stats.p90_spread is not None else None
                ),
                "spread_max": (
                    str(stats.max_spread) if stats.max_spread is not None else None
                ),
                "note": (
                    "spreads are absolute price units; pass --spread-points "
                    "to backtest-bars using a chosen statistic"
                ),
            }
            with arguments.output.open("w", encoding="utf-8") as destination:
                json.dump(report, destination, indent=2)
                destination.write("\n")
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f"Wrote spread statistics to {arguments.output}")
    elif arguments.command == "fill-bar-gaps":
        _validate_output_paths(parser, arguments.input, arguments.output)
        try:
            bars = load_bars_csv(arguments.input, symbol=arguments.symbol)
            filled = fill_bar_gaps(bars)
            count = write_bars_csv(arguments.output, filled)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(
            f"Wrote {count} bars ({count - len(bars)} forward-filled) "
            f"to {arguments.output}"
        )
    elif arguments.command == "mt5-symbols":
        try:
            symbols = mt5_provider.list_symbols(search=arguments.search)
            account = mt5_provider.account_info()
        except (mt5_provider.Mt5Error, ValueError) as error:
            parser.error(str(error))
        finally:
            mt5_provider.shutdown()
        print(
            json.dumps(
                {
                    "source": "MetaTrader 5 terminal (local)",
                    "account": account,
                    "symbols": [
                        {
                            "name": item.name,
                            "description": item.description,
                            "digits": item.digits,
                            "spread_points": item.spread_points,
                            "visible": item.visible,
                        }
                        for item in symbols
                    ],
                },
                indent=2,
            )
        )
    elif arguments.command == "fetch-mt5-ticks":
        _validate_output_paths(parser, None, arguments.output)
        try:
            ticks = mt5_provider.get_ticks(
                arguments.symbol,
                start_epoch_seconds=arguments.start_epoch_seconds,
                end_epoch_seconds=arguments.end_epoch_seconds,
            )
            count = write_ticks_csv(arguments.output, ticks)
        except (mt5_provider.Mt5Error, OSError, ValueError) as error:
            parser.error(str(error))
        finally:
            mt5_provider.shutdown()
        print(f"Wrote {count} MT5 ticks to {arguments.output}")


def _decimal_or_none(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _validate_output_paths(
    parser: argparse.ArgumentParser,
    input_path: Path | None,
    output_path: Path,
) -> None:
    if input_path is not None and input_path.resolve() == output_path.resolve():
        parser.error("input and output paths must be different")
    if output_path.exists():
        parser.error("output file already exists; choose a new path")


def _add_strategy_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--period", type=int, default=20)
    parser.add_argument("--multiplier", type=Decimal, default=Decimal("2"))
    parser.add_argument("--ddof", type=int, choices=(0, 1), default=0)
    parser.add_argument("--entry-z", type=Decimal, default=Decimal("2"))
    parser.add_argument("--stop-z", type=Decimal, default=Decimal("3.5"))
    parser.add_argument("--max-holding-ms", type=int, default=300_000)
    parser.add_argument("--entry-delay-ms", type=int, default=1_000)
    parser.add_argument("--spread-points", type=Decimal, default=Decimal("0"))
    parser.add_argument("--slippage-points", type=Decimal, default=Decimal("0"))
    parser.add_argument("--commission-points", type=Decimal, default=Decimal("0"))


def _add_regime_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mean-reversion-gate",
        action="store_true",
        help="block entries unless the ADF and half-life gates pass",
    )
    _add_regime_tuning_arguments(parser)


def _add_regime_tuning_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--regime-window", type=int, default=1_000)
    parser.add_argument("--regime-max-lag", type=int, default=10)
    parser.add_argument("--regime-significance", type=float, default=0.05)
    parser.add_argument("--regime-min-half-life-seconds", type=float, default=1.0)
    parser.add_argument("--regime-max-half-life-seconds", type=float, default=300.0)


def _regime_gate(
    arguments: argparse.Namespace,
    bars: Sequence[Bar],
) -> RegimeGateReport | None:
    if not arguments.mean_reversion_gate:
        return None
    try:
        return evaluate_regime_gate(
            bars,
            config=_gate_config_from_arguments(arguments),
            bollinger_period=arguments.period,
            bollinger_multiplier=arguments.multiplier,
            bollinger_ddof=arguments.ddof,
            entry_z_score=arguments.entry_z,
        )
    except ValueError as error:
        raise ValueError(f"invalid mean-reversion gate: {error}") from error


def _gate_config_from_arguments(
    arguments: argparse.Namespace,
) -> MeanReversionConfig:
    return MeanReversionConfig(
        window_size=arguments.regime_window,
        adf_max_lag=arguments.regime_max_lag,
        adf_significance=Decimal(str(arguments.regime_significance)),
        minimum_half_life_seconds=Decimal(str(arguments.regime_min_half_life_seconds)),
        maximum_half_life_seconds=Decimal(str(arguments.regime_max_half_life_seconds)),
    )


def _regime_gate_report(gate: RegimeGateReport | None) -> dict[str, object]:
    if gate is None:
        return {"enabled": False}
    return {
        "enabled": True,
        "candidate_entry_bars": len(gate.candidate_bars),
        "eligible_entry_bars": len(gate.eligible_bars),
        "blocked_entry_bars": (len(gate.candidate_bars) - len(gate.eligible_bars)),
        "block_reason_counts": dict(gate.blocked_reason_counts),
        "limits": [
            "gate inputs are limited to closes at or before each bar",
            "eligibility is a research precondition, not an edge claim",
        ],
    }


def _add_deriv_app_id_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--app-id",
        type=int,
        default=os.environ.get("DERIV_APP_ID", "1089"),
        help="Deriv application ID (default: DERIV_APP_ID or testing ID 1089)",
    )


def _add_deriv_token_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--token",
        default=None,
        help=(
            "Deriv API token for account-scoped calls "
            "(legacy authorize; PAT tokens are not supported on this endpoint)"
        ),
    )


def _load_env_file() -> None:
    env_path = Path(".env")
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _config_from_arguments(arguments: argparse.Namespace) -> BacktestConfig:
    return BacktestConfig(
        bollinger_period=arguments.period,
        bollinger_multiplier=arguments.multiplier,
        bollinger_ddof=arguments.ddof,
        entry_z_score=arguments.entry_z,
        stop_z_score=arguments.stop_z,
        max_holding_ms=arguments.max_holding_ms,
        entry_delay_ms=arguments.entry_delay_ms,
        cost_model=CostModel(
            spread_points=arguments.spread_points,
            slippage_points=arguments.slippage_points,
            commission_points=arguments.commission_points,
        ),
    )


def _config_report(config: BacktestConfig) -> dict[str, int | str]:
    return {
        "bollinger_period": config.bollinger_period,
        "bollinger_multiplier": str(config.bollinger_multiplier),
        "bollinger_ddof": config.bollinger_ddof,
        "entry_z_score": str(config.entry_z_score),
        "stop_z_score": str(config.stop_z_score),
        "max_holding_ms": config.max_holding_ms,
        "entry_delay_ms": config.entry_delay_ms,
        "spread_points": str(config.cost_model.spread_points),
        "slippage_points": str(config.cost_model.slippage_points),
        "commission_points": str(config.cost_model.commission_points),
    }


def _walk_forward_scenario(
    bars: Sequence[Bar],
    *,
    name: str,
    config: BacktestConfig,
    train_size: int,
    validation_size: int,
    step_size: int | None,
    purge_bars: int,
    embargo_bars: int,
    regime_eligible: Sequence[bool] | None = None,
) -> dict[str, object]:
    runs = evaluate_walk_forward(
        bars,
        config,
        regime_eligible=regime_eligible,
        train_size=train_size,
        validation_size=validation_size,
        step_size=step_size,
        purge_bars=purge_bars,
        embargo_bars=embargo_bars,
    )
    summary = summarize_walk_forward_runs(runs)
    return {
        "name": name,
        "config": _config_report(config),
        "summary": {
            "fold_count": summary.fold_count,
            "windows_with_trades": summary.windows_with_trades,
            "positive_windows": summary.positive_windows,
            "positive_window_fraction": _decimal_or_none(
                summary.positive_window_fraction
            ),
            "median_net_profit_points": _decimal_or_none(
                summary.median_net_profit_points
            ),
            "worst_net_profit_points": _decimal_or_none(
                summary.worst_net_profit_points
            ),
            "incomplete_windows": summary.incomplete_windows,
        },
        "folds": [
            {
                "train_start": run.fold.train_start,
                "train_end": run.fold.train_end,
                "validation_start": run.fold.validation_start,
                "validation_end": run.fold.validation_end,
                "trade_count": run.metrics.trade_count,
                "net_profit_points": str(run.result.net_profit_points),
                "gross_profit_points": str(run.result.gross_profit_points),
                "spread_cost_points": str(run.result.total_spread_points),
                "slippage_cost_points": str(run.result.total_slippage_points),
                "commission_cost_points": str(run.result.total_commission_points),
                "expectancy_points": _decimal_or_none(run.metrics.expectancy_points),
                "bootstrap_expectancy_ci": (
                    [
                        _decimal_or_none(value)
                        for value in run.metrics.bootstrap_expectancy_ci
                    ]
                    if run.metrics.bootstrap_expectancy_ci is not None
                    else None
                ),
                "open_position_side": (
                    run.result.unclosed_position_side.value
                    if run.result.unclosed_position_side is not None
                    else None
                ),
                "pending_entry_side": (
                    run.result.pending_entry_side.value
                    if run.result.pending_entry_side is not None
                    else None
                ),
            }
            for run in runs
        ],
    }


def _data_audit_report(path: Path, bars: Sequence[Bar]) -> dict[str, object]:
    audit = audit_bars(bars)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "input_file": path.name,
        "input_size_bytes": path.stat().st_size,
        "sha256": digest.hexdigest(),
        "symbol": audit.symbol,
        "interval_ms": audit.interval_ms,
        "bar_count": audit.bar_count,
        "first_open_epoch_ms": audit.first_open_epoch_ms,
        "last_close_epoch_ms": audit.last_close_epoch_ms,
        "observed_span_expected_bars": audit.expected_bars_in_span,
        "observed_span_actual_bars": audit.observed_bars_in_span,
        "observed_span_coverage_fraction": str(audit.coverage_fraction),
        "missing_intervals": audit.missing_intervals,
        "maximum_gap_before_bars": audit.maximum_gap_before_bars,
        "minimum_ticks_per_bar": audit.minimum_tick_count,
        "maximum_ticks_per_bar": audit.maximum_tick_count,
        "bar_sources": list(audit.sources),
        "limits": [
            "coverage applies only between first and last observed bars",
            "a file hash identifies bytes, not data authenticity or provider origin",
            "tick counts do not measure feed completeness",
        ],
    }
