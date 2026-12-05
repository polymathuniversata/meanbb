# Strategy Specification

## 1. Hypothesis

Price tends to move away from and return to a recent local mean. The strategy tests whether a standardized deviation from the moving average has informative short-horizon reversion behavior on the selected Deriv instrument.

This hypothesis must be demonstrated. Bollinger Band touch rules are not presumed to be profitable.

## 2. Default parameters

These values are baseline conventions, not tuned live defaults.

| Parameter | Default | Status |
| --- | --- | --- |
| bar interval | 1 second | must be implemented locally for raw ticks |
| MA type | SMA | baseline |
| MA period | 20 | conventional Bollinger Band default |
| band multiplier | 2.0 | conventional default |
| volatility | population standard deviation | v0 research baseline |
| entry z-score | 2.0 | v0 research baseline; unvalidated |
| exit z-score | 0.0 | mean crossing |
| stop-loss z-score | 3.5 | v0 research baseline; unvalidated |
| max holding period | 300 seconds | v0 research baseline; unvalidated |
| ADF window | 1,000 consecutive closed 1-second bars | v0 research baseline; unvalidated |
| ADF significance | p-value <= 0.05 | v0 research baseline; unvalidated |
| ADF lag selection | constant, AIC, maximum 10 lags | v0 research baseline; unvalidated |
| OU half-life | 1 to 300 seconds, inclusive | v0 research baseline; unvalidated |

All parameters must be configurable and stored with a strategy version.

## 3. Indicator calculation

At completed bar `t`, with close prices `C[i]`:

```text
mean_t = SMA(C[t-N+1:t], N)
sd_t = population or sample standard deviation selected by configuration
upper_t = mean_t + k * sd_t
lower_t = mean_t - k * sd_t
z_t = (C_t - mean_t) / sd_t
```

The SMA and bands must be recomputed with only closes at or before `t`.

## 4. Entry rules

The following defines the **v0 offline research baseline only**. It is not evidence of a profitable strategy and does not authorize demo or live orders.

### Long entry

On a newly closed bar, create a long signal only when:

- all data-quality gates pass;
- at least 1,000 consecutive valid closed 1-second bars are available;
- ADF rejects the unit-root null at p <= 0.05 using the configured v0 test;
- the OU AR(1) estimate yields a valid half-life from 1 through 300 seconds;
- the research portfolio is flat;
- the previous z-score is greater than -2.0 and the current z-score is less than or equal to -2.0;
- the experiment is explicitly enabled.

### Short entry

On a newly closed bar, create a short signal only when:

- all data-quality gates pass;
- the same ADF and half-life gates pass;
- the research portfolio is flat;
- the previous z-score is less than +2.0 and the current z-score is greater than or equal to +2.0;
- the experiment is explicitly enabled.

Signals require an explicit closed-bar flag and are evaluated only after bar closure. No repeated entry is allowed while the z-score remains outside the entry threshold; a new excursion requires returning inside the threshold first. A subsequent experiment may evaluate:

- one confirmation bar,
- mean-reversion regime gating,
- or a rejected extreme but no opposite trend.

Any confirmation delay must be included in backtests.

The v0 strategy emits research signals only; position sizing, trade placement, and account-level risk enforcement are separate, out-of-scope capabilities. A simulator may model one position at a time, but must not be interpreted as executable stake guidance.

## 5. Exit rules

Priority order:

1. stop/risk override;
2. kill switch or disconnection;
3. mean crossing;
4. stop loss;
5. time stop.

### Mean crossing

- after the entry bar, long exits when the first completed-bar close is at or above `mean_t`;
- after the entry bar, short exits when the first completed-bar close is at or below `mean_t`.

The exact fill price must be modeled as bid/ask plus latency/slippage.

### Stop loss

- long stop signal: completed-bar z-score <= -3.5;
- short stop signal: completed-bar z-score >= +3.5;
- the configured threshold is fixed for the trade and evaluated on completed bars;
- stop orders must be reconciled after disconnection.

### Time stop

- close after 300 seconds from the modeled fill if still open;
- holding period uses UTC timestamps;
- an overnight or natural session-stop assumption must not be assumed for 24/7 synthetic trading.

## 6. Mean-reversion gate

Before each candidate entry, calculate:

- Augmented Dickey-Fuller test on the last 1,000 consecutive closed 1-second closes, with a constant, AIC lag selection, and maximum 10 lags;
- OU-style half-life by fitting `Δx[t] = a + b*x[t-1] + error` on that same close-price window, with `phi = 1 + b` and `half-life = -ln(2) / ln(phi)`;
- minimum sample size and valid finite positive indicator variance.

The exploratory gate passes only when:

- ADF p-value <= 0.05;
- the fitted AR(1) coefficient is in (0, 1);
- estimated half-life `-ln(2) / ln(phi)` is between 1 and 300 seconds inclusive;
- all input and output values are finite.

If any condition fails or the test cannot be computed, do not emit an entry signal. Recompute from past and current closed bars only. These thresholds are a preregistered research baseline, not optimized or validated parameters. ADF rejection on price levels and a finite-window AR(1) half-life do not establish future predictability or trading edge. Report gate diagnostics separately from strategy returns and test the gate itself out of sample.

**Implementation status (2026-12-04):** implemented as `evaluate_regime_gate`
in `research/regime_gate.py`, enabled by `--mean-reversion-gate`. It reruns
`assess_mean_reversion` over the trailing window only at candidate
crossings, where the crossing reproduces the entry rule in §4 using closes
at or before that bar. Non-candidate bars are flagged ineligible without a
statistical test. The gate has not been tested out of sample and remains an
unvalidated research precondition.

## 7. Countertrend protections

Do not enter if:

- no recent reliable trades;
- the 1-second stream is stale;
- spread exceeds the configured volatility-adjusted threshold;
- required bars are missing;
- broker state is unknown;
- the instrument symbol has changed;
- a trend or volatility regime filter is not in a valid state.

## 8. Parameter change process

No live parameter change is allowed without:

- versioned configuration;
- code or configuration diff;
- backtest/walk-forward evidence;
- demo result;
- explicit rollback configuration.

## 9. Signal-to-fill convention

- The signal is timestamped at the end of its completed UTC bar.
- The research fill is the first available valid quote strictly after that bar boundary, plus any configured execution delay.
- Never fill at the signal close by default.
- Run sensitivity cases with 1-second and 2-second added delays.
- When executable bid/ask data or Deriv contract costs are unavailable, performance is **not approved**; show the result as gross or proxy-cost research only.
- If a bar or quote is missing at the required fill time, skip the trade rather than forward-fill.

**Implementation status (2026-12-05):** entry and exit fills both honor
`entry_delay_ms`. Each signal schedules at most one pending fill, and the
fill occurs on the first bar whose close is at or after the signal close
plus the delay (for 1-second bars and the default 1,000 ms delay, the next
bar). Exits re-evaluated while a fill is pending are ignored, and a
position still waiting at the end of the replay is reported as unclosed
(`backtest/engine.py`).

## 10. V0 exclusions

- no averaging down, pyramiding, martingale, or stake escalation;
- no overlapping positions;
- no intrabar signal or intrabar stop assumption;
- no live-order execution;
- no claim of edge or expected return before cost-aware walk-forward validation.
