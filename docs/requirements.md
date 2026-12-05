# Requirements

## 1. Objectives

Build a maintainable system that:

- streams and stores Deriv tick data;
- resolves the live instrument symbol;
- aggregates validated ticks into configurable closed bars;
- identifies mean-reversion opportunities;
- manages entries and exits deterministically;
- performs realistic backtesting;
- operates in a demo account first;
- logs every state transition for audit and debugging.

## 2. Target market

### Primary market

- Instrument family: Deriv Volatility Indices
- Target: Volatility 75 (1-second)
- Candidate API symbol: `1HZ75V`
- Account/region: account-specific availability

### Symbol resolution requirement

The application must:

1. call `active_symbols`;
2. select an enabled symbol by canonical display name and/or provider metadata;
3. require an exact symbol match to the configured instrument;
4. stop trading if symbol resolution is ambiguous or unavailable.

Hard-coded fallback symbols are forbidden.

## 3. Functional requirements

### FR-1 Tick ingestion

- connect using Deriv's WebSocket API;
- authorize before private actions;
- subscribe only after symbol resolution;
- maintain monotonic epoch timestamps;
- detect duplicate, out-of-order, and stale ticks;
- reconnect with backoff and resubscribe.

**As-built status (2026-12-04):** only bounded public `active_symbols` and
`ticks_history` request/response fetches exist. There is no live `ticks`
subscription, reconnect/resubscribe loop, or tick store. Duplicate and
out-of-order checks live in `BarAggregator` and run during CSV aggregation
and replay. `BarAggregator.quality()` reports staleness and gaps, but no
live loop or CLI path calls it.

### FR-2 Bar aggregation

- support at least 1-second bars;
- support closed-bar processing only;
- timestamp bars in UTC;
- store open, high, low, close, volume/tick count, and source tick range;
- never alter historical bars after closure.

### FR-3 Indicator calculation

- configurable moving-average period, default 20;
- configurable band multiplier, default 2.0;
- configurable standard-deviation definition, default population and explicitly testable;
- configurable close-price source.

### FR-4 Stationarity validation

- run ADF testing on a rolling/periodic sample;
- calculate OU half-life;
- calculate minimum history;
- block entries when mean-reversion evidence is outside the approved range.

Stationarity tests are gating tools, not proof of future profitability.

**As-built status (2026-12-04):** `research/mean_reversion.py` computes the
ADF and AR(1) half-life diagnostics. `research/regime_gate.py` applies them
causally to trailing closed-bar windows at Bollinger entry crossings, and
`--mean-reversion-gate` passes the resulting flags into replay. The gate is
off by default because it needs `--regime-window` bars (default 1,000)
before any entry is eligible. The engine still accepts externally supplied
`regime_eligible` flags.

### FR-5 Strategy execution

- generate at most one intent per closed bar;
- support long and short entries;
- support mean-cross, time-stop, and stop-loss exits;
- prevent duplicate entries;
- reconcile broker state with local state;
- use idempotency keys for order placement.

### FR-6 Backtesting

- support UTC tick or bar replay;
- prevent look-ahead bias;
- include a bid/ask cost model or a documented spread proxy;
- include slippage and latency assumptions;
- output trade, equity, exposure, and diagnostic data.

**As-built status (2026-12-04):** replay reports each completed trade,
gross/net points, spread, slippage and commission totals, the data audit,
and any open position or pending entry. `PerformanceMetrics` implements
trade count, win rate, expectancy, median, profit factor, trade-level max
drawdown, a per-trade Sharpe-like ratio, and a seeded bootstrap interval.
It does not implement equity/exposure curves, Sortino, annualized return,
turnover, average holding period, or ADF/half-life distributions.

### FR-7 Risk controls

- enforce fixed risk per trade;
- enforce maximum open exposure;
- enforce daily loss limit;
- enforce consecutive-loss limit;
- enforce max drawdown pause;
- enforce data-quality kill switch.

### FR-8 Monitoring

- log structured events;
- expose connection, symbol, stale-data, order, and risk state;
- alert on state transitions and kill switches;
- retain enough history to reproduce a live decision.

**As-built status (2026-12-04):** reports embed a data audit with the input
SHA-256, observed-span coverage, gaps, tick-count range, and source labels.
There is no live event log, monitoring endpoint, alert, or state-transition
history; live-decision logging is not implemented.

## 4. Non-functional requirements

- deterministic configuration
- UTC internal timestamps
- decimal-safe price calculations
- versioned strategy parameters
- reproducible backtests
- testable pure strategy functions
- graceful reconnect and shutdown
- secret-free source control

## 5. Out of scope for the initial release

- machine-learning signal models
- portfolio/multi-instrument allocation
- live-only broker behavior untested on demo
- discretionary manual overrides
- optimization across dozens of highly correlated parameters
- use of overnight hold assumptions for synthetic indices

## 6. Acceptance gates

No code is complete until:

- unit tests cover bar closure and no look-ahead;
- data integrity tests cover duplicates, gaps, and late ticks;
- historical backtest reports include costs and confidence intervals;
- walk-forward validation passes all configured thresholds;
- demo runs for at least 30 trading days or the project-specific approved period;
- a kill switch is tested for API loss, stale data, and risk breach;
- live enablement remains explicitly disabled.
