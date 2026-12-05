# Changelog

Notable changes to this project are recorded here. MeanBB is a research tool:
it does not connect to an account or place orders, and no release is evidence
of a trading edge.

## 0.1.0b1 — 2026-12-05 (beta)

First packaged beta for external testing. Install the wheel directly; see
[the beta guide](docs/beta-release.md).

### Added

- Deterministic closed-bar replay with an explicit execution delay, one
  pending entry and one pending exit per position, point-based
  spread/slippage/commission costs, trade metrics, and explicit open-position
  accounting (`backtest-bars`).
- Purged/embargoed walk-forward validation with a predeclared one-factor
  sensitivity matrix and 1.5x/2x cost stress, reporting every fold including
  no-trade and incomplete windows (`validate-bars`).
- Opt-in, causal ADF and OU half-life entry gate with counted block reasons
  (`--mean-reversion-gate`).
- Synthetic and shuffled control study: observed series, seeded OU at 30 s and
  120 s half-lives, seeded random walk, and shuffled returns with an empirical
  expectancy percentile (`control-suite`).
- Data pipeline: tick-to-bar aggregation, bar audit with SHA-256, gap
  detection, and an explicit forward-fill gap policy (`aggregate-ticks`,
  `inspect-bars`, `fill-bar-gaps`).
- Public read-only Deriv data access: symbol listing, bounded tick history,
  and sequential range paging (`deriv-symbols`, `fetch-deriv-ticks`,
  `fetch-deriv-history`).
- Bid/ask spread summary for cost assumptions (`spread-stats`).
- Optional read-only MetaTrader 5 provider with bid/ask tick history
  (`mt5-symbols`, `fetch-mt5-ticks`; Windows extra).
- Offline, account-independent risk controls (fixed-risk sizing, exposure
  caps, latched pause) as a library, not wired to execution.
- Windows CI running pytest, Ruff lint/format, and `pip check`.

### Changed

- Exit fills now mirror entry fills: an exit signal fills at the first bar at
  or after the signal close plus the configured execution delay, never at the
  signal bar's close. A still-pending exit is reported as an unclosed
  position.
- `control-suite` gains `--no-regime-gate`, which replays every crossing
  while still reporting the gate's candidate and eligible counts, so a gate
  that blocks every crossing no longer forces a `null` observed expectancy
  percentile. The report records the choice in `gate_enabled`.
- Version is `0.1.0b1`, the package declares beta metadata, and the supported
  interpreters are Python 3.11, 3.12, and 3.13 (`>=3.11,<3.14`). The full suite
  passes on CPython 3.11.18, 3.12.16, and 3.13.14, and the CI matrix is
  configured to run each.

### Known limitations

- No account authentication, order placement, live subscriptions, reconnect,
  or persistent tick store.
- No edge demonstrated. Zero-cost replays of 12-hour and 24-hour real-data
  files show negative expectancy; see
  [backtest-protocol.md](docs/backtest-protocol.md) section 7.
- Replay re-validates the whole growing close list on every bar, so long files
  are slow: about 15 minutes for 43,201 bars.
- The control suite applies the gate by default. On the 2,000-bar sample the
  gate blocked every crossing, so the observed and shuffled arms traded
  nothing and no percentile was produced. `--no-regime-gate` bypasses the gate
  for comparison (64 observed trades, -0.278 points, percentile 0 of 3
  shuffles); the 43,201-bar file has not been run.
- The regime gate is evaluated in-sample only and is not validated out of
  sample.
