# Backtest and Validation Protocol

## 1. Data splits

Use chronological splits.

Example:

- 60% development/training
- 20% validation
- 20% final test

Keep the final test unused until model and implementation choices are frozen.

For walk-forward validation:

- advance in fixed windows;
- fit all parameters on the training segment only;
- purge observations whose labels overlap training;
- add an embargo around each boundary;
- test only on future observations;
- ensure indicator warm-up uses only data before the validation decision time;
- report open trades and pending entries at the window boundary separately;
- report the distribution of out-of-sample returns.

Random train/test splits are not appropriate for overlapping time-series signals.

## 2. Look-ahead controls

The backtest must:

- use only closed bars;
- assign signals at bar close plus a configured entry delay;
- use future cost/spread only if a realistic fill model requires it;
- never use future price to derive the signal;
- refit only from past observations;
- preserve UTC timestamps.

The entry fill must not be the signal bar's close. Model the next available tradable price or spread proxy.

## 3. Cost model

Every run must report:

- gross P&L;
- spread cost;
- slippage cost;
- commission or fee;
- financing/swap if applicable;
- funding/stake effect;
- net P&L.

When bid/ask is unavailable, use a documented historical spread proxy and stress it with:

- 1.5x spread;
- 2.0x spread;
- execution latency offsets.

No run may be labeled profitable only before cost modeling.

## 4. Execution model

For each bar or tick:

1. evaluate the signal;
2. calculate intended order;
3. add configured entry latency;
4. apply bid/ask or spread/slippage;
5. generate fill or reject;
6. update position;
7. evaluate exits at the next available bar/tick.

Stop and take-profit fills must not use the stop price unrealistically if the bar trades through it. Use a high/low stress fill policy.

**As-built (2026-12-05):** step 7 is honored. An exit signal schedules a
single pending exit, and the fill occurs at the first bar whose close is at
or after `exit signal close + entry_delay_ms`, the same convention as the
entry fill. A position still pending an exit at the end of the replay is
reported as unclosed rather than filled at the signal close.

## 5. Required metrics

- trade count
- win rate
- average and median profit
- profit factor
- expectancy
- annualized or duration-normalized return
- Sharpe and Sortino
- max drawdown
- max drawdown duration
- turnover
- average holding period
- ADF and half-life distribution
- number and magnitude of parameter changes
- equity curve and underwater curve
- bootstrap confidence intervals

No single metric is sufficient for approval.

**As-built (2026-12-04):** implemented: trade count, win rate, expectancy,
median, profit factor, max drawdown, a per-trade Sharpe-like ratio, and a
seeded bootstrap interval. Missing: annualized return, Sortino, drawdown
duration, turnover, average holding period, and ADF/half-life
distributions.

## 6. Robustness tests

Required perturbations:

- parameter +/- 10%;
- 1.5x and 2x cost;
- alternate standard-deviation denominator;
- entry delay;
- data gaps;
- stale-tick episodes;
- 1-second and provider bar mismatch;
- subperiod and month/week splits;
- Monte Carlo trade/shock resampling.

The current engine supports chronological fold generation, indicator warm-up,
descriptive completed-trade metrics, a seeded IID trade bootstrap, and cost
multiplier scenarios. It does not fit strategy parameters per fold, model
serial dependence in the bootstrap, or implement a high/low stop-fill policy.

The fixed sensitivity matrix includes +/-10% Bollinger period and band-width
perturbations, +/-10% paired entry/stop threshold perturbations, the alternate
standard-deviation denominator, and 1-second/2-second entry delays. Each
scenario changes only one parameter family from the frozen baseline; cost
stresses remain a separate matrix. Compare every predeclared scenario without
selecting a winner on validation or final-test data.

Walk-forward summaries report the number of folds, folds with completed
trades, positive folds among those with completed trades, median and worst
fold net P&L, and folds with an open position or pending entry. No-trade folds
remain in the fold count but are not assigned a zero expectancy or included in
the positive-fold fraction. These aggregates are descriptive and are not
significance or profitability claims.

A control suite (`research/controls.py`, `meanbb control-suite`) addresses the
question of whether the gate and the negative expectancy mean anything. It
replays the observed series beside synthetic OU processes at 30-second and
120-second half-lives, a seeded random-walk series, and shuffled-return
series, all with identical strategy and gate settings. It reports each arm's
crossing counts and missed-trade outcomes plus the shuffled expectancy range
and the observed expectancy's empirical percentile. Synthetic arms are
idealized rather than observed markets, shuffled returns destroy serial
dependence, and the percentile is a descriptive rank, not a significance
test or an approval threshold.

The suite applies the gate by default. `--no-regime-gate` replays every
crossing instead, while still reporting the gate's candidate and eligible
counts, so the observed traded expectancy and the shuffle percentile exist
even when the gate blocks every crossing.

On the 2,000-bar sample the default gated run produced 0 observed and 0
shuffled trades (all 113 candidate crossings were blocked), 40 and 23 trades
for the 30-second and 120-second OU arms, 9 for the random walk, and a `null`
percentile because no observed or shuffled arm realized a trade. The same file
with `--no-regime-gate` produced 64 observed trades at -0.278 points
expectancy, 203 shuffled trades across 3 shuffles, and an observed percentile
of `0`: every shuffled expectancy exceeded the observed one, which is
consistent with the negative observed expectancy rather than with an edge.
Three shuffles are a smoke-test minimum, so treat that percentile as an
illustration of the mode, not as evidence.

## 7. Approval thresholds

Suggested initial thresholds, to be approved before optimization:

- positive net expectancy;
- at least 1,000 historical trades or a justified alternative;
- stable walk-forward median P&L;
- positive performance in at least 60% of validation windows;
- no cost-sensitive sign reversal;
- max drawdown within risk budget;
- no p-value or metric-only approval.

The threshold set must be frozen before searching parameters.

**Measured evidence (2026-12-05):** zero-cost replays of live public
`1HZ75V` data still show no edge after the exit-fill timing change. On
2,000 bars: 64 trades, expectancy -0.278 points, profit factor 0.649, and
one short position still open. On 43,201 bars (12 hours): 1,565 trades,
expectancy -0.047 points, profit factor 0.921, and one long position still
open. Costs were zero, so these figures are optimistic. They are evidence
against proceeding, not an approval.
