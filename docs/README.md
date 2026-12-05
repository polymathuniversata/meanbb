# Mean Reversion and Bollinger Band Trading System

## Purpose

This documentation defines the requirements and evidence base for a quantitative mean-reversion trading system on Deriv's Volatility 75 (1-second) synthetic instrument.

The specifications state intended behavior. Each document also records what
the code actually implements where the two differ; unmet requirements are
labeled as such rather than assumed.

This is a research and engineering specification, not financial advice. Synthetic indices involve substantial risk. All development must proceed through historical and demo validation before any live use.

## Status

- Phase: Sprint 16 — beta release for testing (`0.1.0b1`)
- Primary market: Deriv Volatility 75 (1s)
- Working API symbol: `1HZ75V`
- Symbol status: returned by a live public `active_symbols` call on 2026-12-04,
  which served a 12-hour public `ticks_history` fetch (43,201 one-second
  ticks, no gaps). Account-specific availability remains unverified until an
  authorized `active_symbols` response.
- Strategy: closed-bar mean reversion using Bollinger Bands, with an opt-in
  ADF and OU half-life entry gate
- Market hypothesis: not guaranteed; stationarity and edge must be validated

## Instruments and terminology

The requested "Bollinger bang" is interpreted as a **Bollinger Band** strategy. The requested "V75(1)" is interpreted as a **Volatility 75 1-second synthetic index**.

`1HZ75V` is the candidate API symbol; its verification state is recorded
under Status above and remains account-independent.

## Documentation map

| Document | Purpose |
| --- | --- |
| [quickstart.md](quickstart.md) | Windows setup and end-to-end offline/public-data research workflow |
| [beta-release.md](beta-release.md) | Beta install, ten-minute smoke test, known limitations, and release checklist |
| [requirements.md](requirements.md) | Product scope, acceptance criteria, and non-goals |
| [strategy-spec.md](strategy-spec.md) | Signal, entry, exit, and parameter rules |
| [market-data.md](market-data.md) | Tick/bar schema, aggregation, and data quality |
| [deriv-api.md](deriv-api.md) | Deriv API integration contract |
| [mt5.md](mt5.md) | MetaTrader 5 read-only data provider and gap-fill policy |
| [deriv-mcp-assessment.md](deriv-mcp-assessment.md) | MCP availability, capability fit, and integration decision |
| [backtest-protocol.md](backtest-protocol.md) | Backtest methodology and validation gates |
| [backtest-engine.md](backtest-engine.md) | Implemented replay and cost-model contract |
| [risk-management.md](risk-management.md) | Position sizing, exposure, and kill switches |
| [implementation-plan.md](implementation-plan.md) | Ordered development phases |
| [agile-plan.md](agile-plan.md) | Sprint cadence, backlog, estimates, and initial sprint |
| [Runtime/layout ADR 0001](decisions/0001-runtime-and-project-layout.md) | Initial runtime and source-layout decision |
| [Regime gate ADR 0002](decisions/0002-regime-gate-in-replay.md) | Gate causality, opt-in enforcement, and reporting decision |
| [research-review.md](research-review.md) | Literature review and design implications |
| [bibliography.md](bibliography.md) | Source list and evidence references |

## Core design principles

1. A Bollinger-band crossing is a candidate signal, not evidence of alpha.
2. Every live signal must use only completed bars and pre-entry information.
3. Historical simulations must include spread, slippage, latency, turnover, and missing-data scenarios.
4. Parameter choices require walk-forward and out-of-sample validation.
5. A strategy that passes history tests does not advance to live trading until it passes demo trading.
6. Default behavior on uncertainty or data failure is no trade.
7. Documentation separates the approved specification from implemented
   behavior; every unmet requirement is labeled, not implied.
