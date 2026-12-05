# Implementation Plan

## Phase 0: Confirm requirements

- verify target API symbol live;
- verify account and region;
- verify WebSocket app ID and demo token;
- confirm 1-second tick availability;
- confirm API prices and trade model;
- freeze strategy parameter and risk budgets.

Exit criterion: approved requirements and unresolved facts are listed.

## Phase 1: Data layer

- implement the documented Deriv WebSocket API connection and reconnect;
- implement `active_symbols`;
- implement normalized ticks;
- implement 1-second bar aggregation;
- implement storage;
- implement data-quality checks;
- implement replay.

Exit criterion: deterministically reproduce bars and pass gap/duplicate tests.

**As-built (2026-12-04):** partial. Acquisition is bounded request/response
history written to CSV, not a WebSocket subscription with reconnect. There
is no tick store. `BarAggregator` performs duplicate, ordering, and gap
checks on CSV input and replay only.

Do not introduce a third-party MCP as a runtime data dependency unless it is
source-reviewed and verified to supply the required raw ticks with adequate
provenance. Current findings are recorded in
[deriv-mcp-assessment.md](deriv-mcp-assessment.md).

The current public read-only adapter covers `active_symbols`, bounded
`ticks_history` requests, and sequential range paging. Account-authoritative
symbol verification, independent proof of retrieval completeness, persistent
storage, subscriptions, and reconnect behavior remain unimplemented.

## Phase 2: Research engine

- implement SMA and standard deviation;
- implement Bollinger Bands;
- implement ADF and OU half-life;
- implement pure signal functions;
- implement parameter/version objects.

Exit criterion: unit tests cover formulas, no look-ahead, and closed-bar behavior.

**As-built (2026-12-04):** complete, including the causal regime gate in
`research/regime_gate.py`.

## Phase 3: Backtest engine

- implement event loop;
- implement entry and exit;
- implement cost and slippage models;
- implement metrics;
- implement walk-forward;
- implement data quality simulations.

Exit criterion: historical report is reproducible and passes robustness gates.

**As-built (2026-12-05):** partial. Replay, costs, metrics, folds, stress
scenarios, and the synthetic/shuffled control suite exist. Entry and exit
fills both wait for the configured execution delay. The bootstrap ignores
serial dependence, and no fold fits parameters on training data.

## Phase 4: Risk engine

- implement fixed-risk sizing;
- implement exposure limits;
- implement kill switches;
- implement recovery/reconciliation;
- implement snapshots and alerts.

Exit criterion: fault-injection tests prove no unintended trade.

**As-built (2026-12-04):** partial. Account-independent risk budgets and a
latched pause with three-key reset are implemented offline. There is no live
risk loop and no fault-injection harness.

## Phase 5: Demo adapter

- implement proposal/buy/position reconciliation;
- log order lifecycle;
- run in demo only;
- monitor data and execution quality.

Exit criterion: stable demo operation and no unknown broker state.

**As-built (2026-12-04):** not started. No proposal, buy, position
reconciliation, or order lifecycle exists.

## Phase 6: Promotion review

Promotion requires a formal decision, including:

- final symbol verification;
- final backtest report;
- walk-forward report;
- 30-day demo review;
- kill-switch evidence;
- rollback plan;
- explicit user approval.

Live enablement remains disabled until this gate is completed.

**As-built (2026-12-04):** not started.
