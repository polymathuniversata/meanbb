# Backtest Engine

## Scope

The initial backtest engine replay is deterministic and offline. It consumes immutable closed `Bar` objects and only creates fills from later replay bars.

It does not:

- connect to Deriv;
- fetch historical ticks;
- claim spread or slippage accuracy;
- optimize parameters;
- claim strategy profitability.

## Replay rules

- bars must be strictly chronological;
- bars must be closed;
- gaps with `gap_before_bars > 0` are rejected until an explicit replay gap policy exists;
- strategy indicators consume only closes known at or before the current bar;
- the regime sequence, if supplied, must align exactly with bars;
- a signal bar schedules the fill, not the signal close;
- the entry fill occurs at the first bar at or after `signal close + entry_delay_ms`;
- only one pending entry is represented;
- mean, stop, and time-stop exits are evaluated on completed bars after the
  entry bar, and the modeled exit fill is the first bar at or after
  `exit signal close + entry_delay_ms`, matching the entry fill convention;
- only one pending exit is represented; later exit signals are ignored until
  that fill, and a position still waiting for an exit fill at end-of-replay
  is returned as unclosed rather than dropped;
- open positions and unfilled pending entries are returned explicitly at end-of-replay and are not silently included in realized results.

## Cost model

The cost model uses absolute instrument points:

- spread;
- slippage;
- commission.

Entry and exit fills include spread and slippage away from the bar close. Commission is included in per-fill gross cost and reported separately. Net P&L is the traded mid/point profit less entry and exit costs.

## Regime gate

When `regime_eligible` is supplied, an entry candidate at index `i` is
blocked unless `regime_eligible[i]` is true. `research/regime_gate.py`
produces those flags causally: it evaluates the ADF and OU half-life test
only at Bollinger entry crossings, using closes at or before the crossing
bar. Non-candidate bars are flagged ineligible without running the test. The
gate is a research precondition; it is not an edge claim.

## Control suite

`meanbb control-suite BARS.csv REPORT.json --symbol SYMBOL` replays the
observed series beside predeclared controls: a seeded synthetic OU process
at 30-second and 120-second half-lives, a seeded zero-drift random walk, and
shuffled-return series. The synthetic arms are calibrated from the observed
closes' sample standard deviation, the random walk from observed bar-to-bar
changes, and each shuffle permutes observed close-to-close returns while
keeping the timestamps and gap flags. Every arm reuses the same strategy
settings and, by default, the same gate settings, so differences come only
from the price process. `--no-regime-gate` replays every crossing without the
gate but still reports the gate's candidate and eligible counts as
diagnostics, so a gate that blocks every crossing no longer forces a `null`
observed expectancy percentile; the report records the choice in
`gate_enabled`.

The report records each arm's candidate/eligible crossing counts, completed
trade count, expectancy, and profit factor, plus the shuffled expectancy
range and the share of shuffled expectancies at or below the observed one.
That share is a descriptive empirical rank, not a p-value or significance
test, and shuffled returns destroy serial dependence. The controls cannot
prove an edge, a profitable strategy, or that the gate blocks unprofitable
trades; a result is only as informative as its assumed price process.

## Unresolved requirements

- executable historical bid/ask data;
- Deriv contract-specific fees;
- high/low intrabar stop-fill policy;
- realistic latency distribution;
- a replay policy for missing bars and gaps;

## Walk-forward and descriptive metrics

The walk-forward helper creates rolling, chronological folds with explicit
purge and embargo bars. Earlier bars are used only to warm up indicators;
trade generation starts at each validation boundary. Strategy settings are
fixed for all folds. The helper does not optimize or fit parameters on training
data, and externally supplied regime flags must be generated causally.

Metrics are calculated from completed net trade outcomes only. They include
trade count, win rate, expectancy, median, profit factor, trade-level drawdown,
and an unannualized per-trade Sharpe-like ratio. Not implemented: Sortino,
annualized or duration-normalized return, turnover, average holding period,
and ADF/half-life distributions. A seeded bootstrap interval
is provided as a descriptive IID resampling diagnostic; it does not account
for serial dependence and is not evidence of statistical significance.

The end-of-replay fields expose open positions and pending entries. Metrics do
not mark open positions to market, so callers must report them separately and
must not interpret completed-trade metrics as total replay performance when
either field is non-empty.

## Local CSV replay

`meanbb backtest-bars BARS.csv REPORT.json --symbol SYMBOL` loads the closed-bar
CSV emitted by the offline aggregator and writes a JSON report. It checks the
requested symbol, interval alignment, OHLC relationships, tick timestamps, and
strict input columns. It also checks that intervals stay consistent and the
recorded gap counts match timestamp boundaries. Bars with gaps are rejected by
the current replay engine; no prices or bars are imputed at replay time.
Feed gaps may instead be resolved upstream with the explicit `fill-bar-gaps`
forward-fill transform, which marks synthetic bars with `source`
`forward_fill` so reports retain provenance (see
[mt5.md](mt5.md) and [market-data.md](market-data.md)).

Strategy settings and point-based cost assumptions can be set with
`--period`, `--multiplier`, `--ddof`, `--entry-z`, `--stop-z`,
`--max-holding-ms`, `--entry-delay-ms`, `--spread-points`,
`--slippage-points`, and `--commission-points`. Defaults reproduce the
`BacktestConfig` research defaults and zero cost is not a realistic-cost
assumption. The JSON report records the selected configuration, descriptive
completed-trade metrics, gross/net points and cost totals, each completed
trade, and any open position or pending entry. It explicitly labels itself
research-only and makes no profitability claim. Results are only as reliable
as the input data and modeled fills.

## Walk-forward sensitivity report

`meanbb validate-bars BARS.csv REPORT.json --symbol SYMBOL --train-size N
--validation-size N` runs fixed-parameter chronological folds and reports the
baseline plus each predeclared one-factor scenario. It also reports baseline
cost assumptions stressed at 1.5x and 2x. Optional `--step-size`,
`--purge-bars`, and `--embargo-bars` control the folds. All strategy, fill-delay,
and cost flags are the same as `backtest-bars`.

The JSON retains each fold's index ranges, trade count, net/gross points, cost
totals, trade expectancy, bootstrap diagnostic, and incomplete position
status. Aggregates preserve no-trade folds in the fold count and report their
absence of a positive-window fraction where no fold traded. The command does
not rank or select scenarios. Gaps in the input remain rejected; the only
accepted gap handling is the explicit upstream `fill-bar-gaps` transform,
whose synthetic bars are labeled `forward_fill` in audit output.

Both replay reports include the validated input's byte size and SHA-256 along
with observed-span coverage and gap diagnostics. `inspect-bars` emits the same
data audit without running a strategy. Coverage is limited to the input's
observed endpoints, and the hash identifies bytes only; neither proves source
authenticity or completeness.
