# Agile Delivery Plan

## Working agreement

- **Cadence:** Two-week sprints (provisional; revisit after the first sprint).
- **Estimation:** Fibonacci story points: 1, 2, 3, 5, 8, 13. Points represent relative complexity, uncertainty, and effort—not hours.
- **Initial capacity:** No team velocity is known. Sprint 1 is deliberately limited to 8 committed points; plan future sprint capacity from observed throughput.
- **Work tracking:** This document is the initial source of truth until a project board is selected.
- **Release safety:** No live trading. Demo and offline research only until the promotion gate in [implementation-plan.md](implementation-plan.md) is satisfied and explicitly approved.

## Board states

| State | Meaning |
| --- | --- |
| Backlog | Not selected for an active sprint |
| Ready | Acceptance criteria are clear and dependencies are met |
| In progress | Actively being implemented or researched |
| Blocked | Cannot proceed; blocker and owner are recorded |
| Review | Implementation is complete and awaiting review/verification |
| Done | Acceptance criteria are met and evidence is recorded |

Keep work in progress small: one primary story in progress per contributor. Split stories larger than 8 points before pulling them into a sprint.

## Definition of Ready

A story is Ready when:

- it has a user/business outcome;
- scope and acceptance criteria are testable;
- dependencies and external access requirements are identified;
- relevant docs or API references are linked;
- it is estimated at 8 points or less, or has been split.

## Definition of Done

A story is Done when:

- acceptance criteria pass;
- automated tests or other objective verification evidence are recorded;
- related documentation is updated;
- secrets and account credentials are not committed;
- no live-trading behavior is enabled by default;
- code review is complete for code changes.

## Epics

| Epic | Outcome |
| --- | --- |
| E1: Product and market validation | Confirm instrument, data access, and strategy contract |
| E2: Market data foundation | Ingest, normalize, persist, and replay ticks/bars |
| E3: Research and strategy engine | Implement indicators, regime tests, and deterministic signals |
| E4: Backtesting and validation | Evaluate realistic costs and out-of-sample performance |
| E5: Risk and demo execution | Enforce risk controls and validate broker lifecycle in demo |
| E6: Release readiness | Complete operational, security, and promotion checks |

## Initial backlog

Estimates are initial planning values and may be re-estimated when work is better understood.

| ID | Story | Epic | Points | State | Depends on |
| --- | --- | --- | ---: | --- | --- |
| AG-01 | As a researcher, I can identify the exact active V75 (1s) API symbol so data requests target the intended instrument. | E1 | 3 | Ready | Demo/API access |
| AG-02 | As a researcher, I can define the v0 strategy contract so entries, exits, timing, and costs are unambiguous. | E1 | 5 | Done | None |
| AG-03 | As a developer, I can run the project and its tests locally so later work has a repeatable foundation. | E2 | 3 | Done | Runtime/layout decision |
| AG-04 | As a researcher, I can transform normalized ticks into deterministic closed 1-second bars. | E2 | 8 | Done | AG-03 |
| AG-05 | As a researcher, I can detect gaps, duplicates, out-of-order, and stale ticks so downstream signals can be gated on valid data. | E2 | 5 | Done | AG-04 |
| AG-06 | As a researcher, I can calculate Bollinger Bands and z-scores from completed bars only. | E3 | 5 | Done | AG-04 |
| AG-07 | As a researcher, I can evaluate mean-reversion evidence and half-life without look-ahead. | E3 | 8 | Done | AG-04 |
| AG-08 | As a researcher, I can replay historical bars with explicit fill delay and trading costs. | E4 | 8 | Done | AG-04, AG-06 |
| AG-09 | As a researcher, I can compare strategy results across chronological walk-forward windows and robustness checks. | E4 | 8 | Done | AG-07, AG-08 |
| AG-10 | As an operator, I can enforce position, daily-loss, drawdown, and stale-data limits that pause trading. | E5 | 8 | Done | AG-02, AG-03 |
| AG-11 | As an operator, I can run and reconcile the strategy against a demo account without duplicate orders. | E5 | 8 | Blocked | AG-01, AG-10; requires verified symbol and demo API access |
| AG-12 | As a release owner, I can review evidence and explicitly approve or reject promotion readiness. | E6 | 3 | Backlog | AG-09, AG-11 |
| AG-13 | As a developer, I can use a documented runtime and project layout so the first implementation is consistent. | E2 | 3 | Done | None |
| AG-14 | As a researcher, I can evaluate v0 entry and exit signals deterministically from closed bars. | E3 | 5 | Done | AG-06, AG-07 |
| AG-15 | As a researcher, I can run a predeclared one-factor robustness matrix and summarize all walk-forward folds without hiding no-trade or incomplete windows. | E4 | 5 | Done | AG-09 |
| AG-16 | As a researcher, I can validate normalized tick CSV files and produce closed-bar CSVs for offline replay. | E2 | 5 | Done | AG-04 |
| AG-17 | As a researcher, I can validate exported closed-bar CSVs and produce an explicit, research-only replay report. | E4 | 5 | Done | AG-08, AG-16 |
| AG-18 | As a researcher, I can run fixed walk-forward folds and export every predefined sensitivity and cost-stress result without ranking scenarios. | E4 | 5 | Done | AG-09, AG-16 |
| AG-19 | As a researcher, I can inspect bar-file coverage and identify exact input bytes in audit and replay reports. | E2 | 3 | Done | AG-16 |
| AG-20 | As a researcher, I can assess whether a Deriv MCP can safely and adequately support the required V75 (1s) data workflow. | E1 | 2 | Done | None |
| AG-21 | As a researcher, I can query Deriv's public active symbols and bounded historical ticks without credentials or trading methods. | E2 | 5 | Done | AG-20 |
| AG-22 | As a researcher, I can retrieve a bounded public Deriv tick range across sequential pages while rejecting ambiguous boundaries. | E2 | 5 | Done | AG-21 |
| AG-23 | As a developer, I can run repeatable Windows/Python CI checks on pushes and pull requests. | E6 | 2 | Done | None |
| AG-24 | As a researcher, I can follow a documented end-to-end quickstart for public data and offline analysis. | E2 | 1 | Done | AG-21, AG-22 |

## Sprint 1 — Discovery and contract

**Status:** Completed  
**Goal:** Resolve the choices that materially affect the first implementation and establish a reviewable, testable project contract.  
**Planned load:** 8 points; keep capacity conservative until actual team velocity is known.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-02 | Define the v0 strategy contract | 5 | Done | [strategy-spec.md](strategy-spec.md) defines v0 research signals, gates, exits, timing, fill assumptions, costs, and safety exclusions |
| AG-13 | Record the initial runtime and project-layout decision | 3 | Done | [ADR 0001](decisions/0001-runtime-and-project-layout.md) records runtime, tooling approach, and package layout |

### Sprint 1 backlog (not committed)

- AG-01 (3 points) is ready once demo/API access is available. If access arrives and capacity permits, the team may pull it in; it is not part of the 8-point commitment.

### Sprint 1 review

Sprint 1 completed 8 points (AG-02 and AG-13). No historical team velocity is inferred from this single sprint. Do not claim API symbol verification without an actual `active_symbols` response from the target account.

## Sprint 2 — Data foundation

**Status:** Completed  
**Goal:** Build a deterministic, data-quality-aware tick-to-bar foundation.  
**Committed load:** 13 points for AG-04 and AG-05. AG-03 was completed as enabling work before this commitment; no historical team velocity is inferred.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-04 | Aggregate normalized ticks into deterministic closed bars | 8 | Done | Decimal-safe immutable bars, UTC boundaries, no synthetic empty bars, and replay/order tests pass |
| AG-05 | Enforce data-quality gates | 5 | Done | Duplicate/order/symbol errors, stale stream detection, and gap threshold behavior are covered by tests |

### Sprint 2 review

Completed: 13 points. Verification: 15 tests pass; Ruff lint and format checks pass. The implementation consumes normalized ticks and does not depend on Deriv API access.

AG-01 remains Ready but requires target-account API access. Do not claim the instrument symbol is verified without a live `active_symbols` response. No provider connection, storage, or order execution is included in this sprint.

## Sprint 3 — Strategy and research engine

**Status:** Completed  
**Goal:** Calculate deterministic closed-bar indicators and test whether the specified mean-reversion assumptions hold.  
**Committed load:** 13 points for AG-06 and AG-07.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-06 | Calculate Bollinger Bands and z-scores from closed-bar closes | 5 | Done | Decimal implementation, configurable period/multiplier/ddof, warm-up and zero-variance handling; tests pass |
| AG-07 | Evaluate ADF and OU-style half-life diagnostics | 8 | Done | Configurable trailing window, ADF constant/AIC/max-lag contract, AR(1) half-life, explicit gate reasons, and tests pass |
| AG-14 | Evaluate v0 research signals deterministically from closed bars | 5 | Done | Explicit closed-bar, data quality, regime, and enabled gates; entry crossings, mean/stop/time exits, and priority rules are tested |

Sprint 3 completed 18 points including AG-14, a 5-point extension after dependency refinement. Verification: 50 tests pass; Ruff lint/format and package checks pass. The 5-point scope increase over the 13-point commitment is recorded rather than hidden. No market data has been used to claim strategy performance.

## Sprint 4 — Backtest and robustness

**Status:** Completed  
**Goal:** Produce cost-aware, chronological out-of-sample evidence.  
**Committed load:** 16 points for AG-08 and AG-09; this updates the prior 8-point plan after refinement.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-08 | Replay historical bars with explicit fill delay and proxy costs | 8 | Done | Closed chronological replay, later-bar entry fills, exit accounting, gap rejection, spread/slippage/commission reporting, and tests pass |
| AG-09 | Evaluate fixed strategy settings across chronological folds and cost stresses | 8 | Done | Purged/embargoed rolling folds, validation-only replay with warm-up, explicit incomplete positions, trade metrics, deterministic bootstrap diagnostic, and cost-stress tests pass |

Sprint 4 completed 16 points after refining scope. Verification: 68 tests pass; lint, format, dependency, and docs-link checks pass. No historical tick data or real fill/spread assumptions have been claimed, and no parameter tuning or performance claim is made.

## Sprint 5 — Risk and demo

**Status:** Completed  
**Goal:** Add offline risk safeguards and prepare the verified requirements for demo-only operations.  
**Committed load:** 8 points for AG-10.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-10 | Enforce account-independent risk limits and latched pauses | 8 | Done | Fixed-risk budgets, exposure/headroom caps, fail-closed data/broker checks, loss limits, latched pause and reset behavior tested |

Sprint 5 progress: AG-10 completed for 8 points. Verification: 88 tests pass; lint, format, dependency and documentation checks pass.

AG-11 is blocked on target-account API access and verified symbol resolution (AG-01). No live trading is in scope.

## Sprint 6 — Robustness reporting

**Status:** Completed  
**Goal:** Make sensitivity analysis repeatable and report all walk-forward windows without selecting a favorable scenario.  
**Committed load:** 5 points for AG-15.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-15 | Generate a predeclared one-factor robustness matrix and aggregate walk-forward results | 5 | Done | Deterministic parameter, denominator, and delay scenarios; fold summary reports no-trade and incomplete windows; tests and protocol documentation updated |

Sprint 6 completed 5 points. Verification: 92 tests pass; Ruff lint/format and dependency checks pass. This extends AG-09 with reporting and predefined scenarios; it does not fit parameters or establish profitability. AG-11 remains blocked pending API access and symbol verification.

## Sprint 7 — Offline data preparation

**Status:** Completed  
**Goal:** Enable reproducible local tick-file preparation without requiring broker access.  
**Committed load:** 5 points for AG-16.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-16 | Validate normalized tick CSV and export closed OHLC bars | 5 | Done | Strict header/value checks, Decimal-safe tick loading, gap-preserving aggregation, CLI command, and format/CLI tests |

Sprint 7 completed 5 points. This provides a local-file path into the existing research engine; it does not provide Deriv connectivity, verify symbols, or claim market-data provenance.

## Sprint 8 — Offline replay workflow

**Status:** Completed  
**Goal:** Connect prepared local bar files to the existing deterministic replay engine with an auditable report.  
**Committed load:** 5 points for AG-17.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-17 | Validate closed-bar CSV input and emit a research-only replay report | 5 | Done | Strict bar schema and OHLC/timestamp validation, explicit config/cost flags, structured JSON with incomplete-state reporting, and CLI/data tests |

Sprint 8 completed 5 points. Verification: 110 tests pass; Ruff lint/format and dependency checks pass; local Markdown links resolve. The report is descriptive, rejects gaps without an explicit gap policy, and does not establish profitability or provide broker connectivity.

## Sprint 9 — Walk-forward reporting

**Status:** Completed  
**Goal:** Produce reproducible chronological fold reports and run the already-declared sensitivity matrix on local bar files.  
**Committed load:** 5 points for AG-18.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-18 | Export all fixed walk-forward and robustness scenario results | 5 | Done | CLI runs chronological folds, all one-factor scenarios and 1.5x/2x cost stress; JSON includes fold-level outcomes, no-trade and incomplete-window reporting |

Sprint 9 completed 5 points. Verification: 112 tests pass; Ruff lint/format and dependency checks pass. Results are descriptive, fixed-parameter, and unranked; gaps are rejected and no profitability conclusion is implied.

## Sprint 10 — Data audit and provenance

**Status:** Completed  
**Goal:** Make observed data coverage and input identity explicit before results are interpreted.  
**Committed load:** 3 points for AG-19.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-19 | Report bar-file coverage, gaps, tick-count range, source labels, and SHA-256 | 3 | Done | Reusable bar audit, `inspect-bars` command, and audit details embedded in backtest/walk-forward reports |

Sprint 10 completed 3 points. Verification: 115 tests pass; Ruff lint/format and dependency checks pass. Audit coverage is bounded to observed file endpoints; file hashing does not establish data authenticity or completeness.

## Sprint 11 — Deriv MCP assessment

**Status:** Completed  
**Goal:** Verify available Deriv MCP options against the project's 1-second tick-data, provenance, and credential-safety requirements.  
**Committed load:** 2 points for AG-20.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-20 | Assess MCP availability and suitability for V75 (1s) research data | 2 | Done | Documented tool availability, reviewed public project capability claims, rejected unsuitable MCP runtime integration, and retained the official WebSocket API as the future acquisition path |

Sprint 11 completed 2 points. No MCP server was installed or run and no credentials were supplied. AG-01 remains unverified until the target account's `active_symbols` response is available; AG-11 remains blocked on that verification and demo API access.

## Sprint 12 — Deriv public read-only data

**Status:** Completed  
**Goal:** Add a testable, read-only path from Deriv's documented public WebSocket API to the existing normalized-tick CSV workflow.  
**Committed load:** 5 points for AG-21.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-21 | Query public active symbols and bounded `ticks_history` responses | 5 | Done | Added pinned-schema WebSocket adapter, decimal-safe response parsing, explicit timeout/error handling, normalized CSV export, and mocked protocol tests; no API token or trading request support |

Sprint 12 completed 5 points. At that sprint close, history paging remained future work; it was addressed in Sprint 13. Public symbol listing is not account-authoritative. At that sprint close no
live response had verified `1HZ75V`; a live public `active_symbols` response
and a 12-hour public `ticks_history` fetch did so on 2026-12-04. Authenticated account resolution, live subscriptions, and reconnect remain future work.

## Sprint 13 — Product readiness and bounded history

**Status:** Completed  
**Goal:** Complete the documented public-data workflow with bounded range pagination, repeatable CI, and an operator-facing quickstart.  
**Committed load:** 8 points for AG-22, AG-23, and AG-24.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-22 | Retrieve an explicit tick range across bounded sequential pages | 5 | Done | Added fail-closed overlap, progress, and page-bound checks, with 12 focused tests and CLI coverage |
| AG-23 | Add Windows/Python automated CI | 2 | Done | Added workflow for pytest, Ruff lint/format, and dependency checks; YAML parsed locally, workflow not yet run on GitHub |
| AG-24 | Document public acquisition and offline research quickstart | 1 | Done | Quickstart covers setup, single-batch and paged acquisition, aggregation, audit, replay, and validation; all local links resolve |

Sprint 13 completed 8 points. Verification: 145 tests pass; Ruff lint and format checks pass; `pip check` passes; local Markdown links resolve in 16 files; the CI workflow YAML parses and the new CLI help path runs. Earlier live public requests returned HTTP 520. On 2026-12-04 a live public
request succeeded and returned 43,201 one-second ticks over 12 hours for
`1HZ75V`, so the symbol is now verified against a live response. The range helper relies on the provider returning a complete result when a page is shorter than requested; the response schema does not independently prove range coverage. Authenticated account resolution, live subscriptions, and reconnect remain future work.

## Post-sprint field findings (2026-12-01 → 2026-12-04)

Live verification work outside a committed sprint:

- `1HZ75V` confirmed via public `active_symbols` as "Volatility 75 (1s)
  Index" (`exchange_is_open: 1`, not suspended). AG-01 remains open pending
  account-authoritative confirmation.
- The legacy `ws.derivws.com` endpoint continued returning HTTP 520. The
  public options endpoint `wss://api.derivws.com/trading/v1/options/ws/public`
  serves the same JSON protocol; `DERIV_WS_URL` selects it. Its
  `active_symbols` schema differs and is now parsed.
- Observed cap: `ticks_history` returns at most ~2,000 ticks per response on
  the new endpoint. Verified 12-hour range fetch: 43,201 ticks → 43,201
  closed bars, zero gaps, 100% observed-span coverage, using
  `--page-size 2000`.
- First real-data replay (v0 defaults, zero costs, 12h): 1,565 trades,
  expectancy -0.026 points/trade, profit factor 0.954, bootstrap CI includes
  zero. No edge demonstrated; real costs are not yet modeled. These figures
  predate the 2026-12-05 exit-fill timing change; current numbers are in
  [backtest-protocol.md](backtest-protocol.md) §7.
- `deriv-symbols --token` added for authorized read-only symbol listing
  (explicit flag only). The issued `pat_` token targets the newer
  `api.derivws.com` API, which uses OTP-authenticated sockets; that flow is
  unimplemented, so account-authoritative verification remains blocked on
  either a legacy API token or the OTP integration.
- MT5 provider added (`mt5-symbols`, `fetch-mt5-ticks`): read-only tick
  history from the local terminal on a Deriv-Demo account, including
  bid/ask. Verified ~85k ticks/24h depth; feed is ~99% complete.
- `fill-bar-gaps` gap policy added (user-approved): synthetic
  `forward_fill` bars, `tick_count` 0, provenance preserved in audit.
- `spread-stats` added: V75 (1s) spread measured constant at 1.22 price
  units over 24h.
- First cost-aware replay pending: zero-cost 24h MT5 result was 3,172
  trades, expectancy -0.019 points/trade, profit factor 0.966, CI includes
  zero; consistent with the Deriv 12h result (-0.026). No edge demonstrated.

## Sprint 14 — As-built docs and regime gate

**Status:** Completed  
**Goal:** Make the documentation state the implemented behavior truthfully
and close the documented-but-unwired mean-reversion gate.  
**Committed load:** 8 points.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-25 | Align the docs with the implemented code and record measured evidence | 3 | Done | Docs separate specification from as-built status; stale counts, symbol status, and unimplemented claims corrected |
| AG-26 | Enforce the ADF/OU half-life gate at candidate crossings | 5 | Done | `research/regime_gate.py`, package exports, `--mean-reversion-gate` flags, `regime_gate` report section, and 8 new tests |

Sprint 14 completed 8 points. Verification: 160 tests pass and `pip check`
passes; Ruff lint and format pass on the files this sprint changed. The
in-progress `providers/mt5.py` that appeared during the sprint was not part of
it and did not pass those checks when the sprint closed. The gate is opt-in, causal, and untested out of
sample. Measured zero-cost replays of public `1HZ75V` data showed negative
expectancy (details in [backtest-protocol.md](backtest-protocol.md) §7), so
no promotion or live use is implied.

## Sprint 15 — Exit-fill timing and controls

**Status:** Completed  
**Goal:** Make exit fills obey the signal-to-fill convention and add an
interpretable control study for the gate and the negative expectancy.  
**Committed load:** 5 points.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-27 | Fill exits at the next available bar under the configured delay | 3 | Done | Replay schedules one pending exit per position, fills it at the first bar at or after `exit signal close + entry_delay_ms`, and reports a still-pending exit as an unclosed position; engine and walk-forward tests updated |
| AG-28 | Compare the gate and expectancy against synthetic and shuffled controls | 2 | Done | Seeded OU (30s/120s half-life), random-walk, and shuffled-return arms with identical settings; observed expectancy percentile over shuffles; CLI `control-suite`, module tests, and docs |

Sprint 15 completed 5 points. Verification: the full test suite passes;
Ruff lint and format pass on the touched files. The control suite is
descriptive: idealized controls and a descriptive percentile cannot prove
an edge or a profitable strategy.

## Sprint 16 — Beta release for testing

**Status:** Completed  
**Goal:** Package a versioned beta that an outside tester can install, run end
to end, and report on, without changing any strategy behavior.  
**Committed load:** 3 points.

| ID | Story | Points | State | Exit evidence |
| --- | --- | ---: | --- | --- |
| AG-29 | As an external tester, I can install a versioned beta build and follow one documented smoke test | 3 | Done | `0.1.0b1` builds a wheel and sdist; tester guide, changelog, and release checklist added; version metadata guarded by tests; repository-wide Ruff lint and format pass |
| AG-30 | As a tester, I can compare the observed expectancy and shuffle percentile without the gate when it blocks every crossing | 2 | Done | `control-suite --no-regime-gate` replays every crossing but still reports gate candidate/eligible counts; report exposes `gate_enabled`; module and CLI tests cover the blocked-gate case |

Sprint 16 completed 3 planned points and a 2-point follow-up (AG-30).
Verification: 187 tests pass; `ruff check .`
and `ruff format --check .` pass on the whole repository; the wheel installs
into a clean virtual environment and reports `0.1.0b1`. No strategy, gate, or
fill behavior changed in this sprint, and a beta build does not advance the
promotion gate.

## Sprint ceremonies

- **Sprint planning:** Confirm a single sprint goal, dependency readiness, and capacity; select stories only when their acceptance criteria are testable.
- **Daily check-in:** Review progress, blockers, and whether work remains aligned to the sprint goal.
- **Sprint review:** Demonstrate completed outcomes and inspect evidence, not just activity.
- **Retrospective:** Choose one process improvement and carry it into the next sprint.
- **Backlog refinement:** Re-estimate only when new information changes the size or risk of the story.

## Change control

If a story's scope changes, update its acceptance criteria and estimate before continuing. If an external dependency blocks it, record the blocker and pull ready work instead. Do not silently expand the sprint or lower a safety gate to meet a date.
