# ADR 0002: Mean-Reversion Gate in Replay

- Status: Accepted
- Date: 2026-12-04
- Sprint: 14

## Context

`strategy-spec.md` §4 requires ADF and OU half-life evidence before a
candidate entry, but the implementation assessed those diagnostics only as
standalone research functions. Nothing connected them to entries, so the
documented gate had no effect on any replay or report.

## Decision

- Add `evaluate_regime_gate` in `research/regime_gate.py`, returning per-bar
  eligibility flags plus candidate, eligible, and blocked counts.
- Evaluate the test only at candidate crossings that reproduce the entry rule:
  the previous z-score is inside the threshold and the current one is at or
  beyond it. Non-candidate bars are flagged ineligible without running
  `adfuller`, which keeps a replay affordable.
- Keep the gate causal: the crossing at bar `i` uses only closes at or before
  `i`, and the ADF window ends at `i`.
- Make it opt-in with `--mean-reversion-gate` instead of always on, because a
  default gate would block every replay shorter than the 1,000-bar window and
  change existing results.
- Report it as `regime_gate` in replay and walk-forward JSON, and keep
  accepting externally supplied `regime_eligible` flags in the engine.

## Consequences

- The gate now blocks entries instead of being dead code, and reports count
  the candidates it blocked and why.
- Replays shorter than the regime window cannot enter a trade while the gate
  is enabled.
- The gate is a research precondition: it has not been tested out of sample
  and does not establish an edge.
- Measured on the 2,000-bar live `1HZ75V` file, the gate found 113 candidate
  crossings and blocked all 113. Reasons are counted per candidate, and one
  candidate can cite several, so they exceed the blocked-bar count: 59
  `insufficient_history`, 54 `adf_unit_root_not_rejected`, 22
  `half_life_outside_range`, 5 `ar1_not_mean_reverting`. The replay then
  placed no trades, so enabling the gate changes results substantially and must
  never be enabled silently.
