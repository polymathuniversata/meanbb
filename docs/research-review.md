# Quantitative Research Review

## 1. Mean reversion

The Ornstein-Uhlenbeck process defines a continuous-time mean-reverting process:

```text
dX_t = kappa * (mu - X_t) dt + sigma * dW_t
```

For discrete AR(1) form:

```text
X_t = alpha + beta * X_(t-1) + epsilon_t
```

A beta less than 1 suggests reversion. An ADF test may reject a unit-root null, while half-life is approximately:

```text
half-life = -ln(2) / ln(beta)
```

ADF and half-life do not prove profitability. They are statistical gates for a trading specification.

## 2. Bollinger Bands

The conventional Bollinger Band uses:

- 20-period SMA;
- upper/lower band at 2 standard deviations;
- adaptive standard deviation rather than fixed percentage envelopes.

For 1-second data, 20 observations means only 20 seconds of close history. This does not by itself represent economic market cycles. The period and band width must be validated on the target instrument.

Population versus sample standard deviation must be explicit. It changes a band by a very small factor but can alter boundary entries and exits on high-frequency data.

## 3. Synthetic-index considerations

Deriv states that synthetic indices are available around the clock and are not affected by regular market hours or real-world market/liquidity risks. This removes exchange session effects but does not remove:

- provider algorithm behavior;
- spread effects;
- slippage;
- API outage;
- instrument or symbol changes;
- data quality anomalies;
- jump behavior.

The 1-second `1HZ75V` target was verified live on 2026-12-04 by a public
`active_symbols` response and a 12-hour public `ticks_history` fetch
(43,201 one-second ticks, no gaps). It must not be assumed to match a normal Volatility 75 instrument.

## 4. Backtest reliability

The following controls are mandatory:

- chronological splits;
- walk-forward validation;
- purge and embargo;
- closed-bar signals;
- realistic fill and cost models;
- probability-of-backtest-overfitting controls;
- multiple-testing awareness;
- bootstrap or Monte Carlo robustness checks.

## 5. Position sizing

Fixed fractional risk is the baseline. Kelly can improve capital growth in an ideal known distribution but full Kelly can produce severe drawdowns and is unstable with estimated edge. If used, cap it and apply a fraction.

## 6. Conclusions

The proposed system is scientifically acceptable as a research design if:

- stationarity is tested on each instrument and period;
- every signal is closed-bar;
- every backtest includes costs;
- validation is chronological;
- live activity starts in demo;
- failure behavior is conservative.
