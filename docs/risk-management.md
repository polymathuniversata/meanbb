# Risk Management

## 1. Position sizing

The baseline uses fixed fractional risk:

```text
risk_amount = account_equity * risk_fraction
quantity = risk_amount / entry_to_stop_distance
```

The implemented risk guard returns only a maximum monetary risk budget. It does **not** convert that amount into Deriv stake, contract size, lots, or executable quantity. Provider contract, payout, margin, and account rules must be verified before an adapter can use the budget.

The system must not:

- exceed contract or leverage limits;
- use full Kelly;
- increase stake after losses;
- add to an existing losing position unless a separately approved design allows it;
- rely on estimated historic edge as a live risk guarantee.

## 2. Recommended baseline limits

| Risk control | Initial candidate |
| --- | --- |
| risk per trade | 0.25% of equity |
| max open exposure | 1.0% of equity |
| daily loss | 1.0% of starting equity |
| max drawdown pause | 5% from peak |
| consecutive losses | 5 |
| fractional Kelly | 0.25-0.50 of estimated Kelly, if Kelly is used |

These are governance candidates, not automatically approved thresholds.

The initial `RiskLimits` defaults encode these candidate percentages. They are configuration defaults for offline tests, not approved live-account settings.

An instrument-specific `max_spread_points` is intentionally **required for approval**. If it is unset, the guard latches a pause; a generic point threshold is not safe across instruments or account quote formats. The proposed risk budget also subtracts already-open risk from exposure, daily-loss, and drawdown headroom.

## Risk guard behavior

Before any proposed risk commitment, `RiskGuard.evaluate` checks:

- API connection, data quality, symbol match, and known broker state;
- tick age and spread against configured maxima;
- consecutive-loss, daily-loss, and peak-drawdown thresholds;
- per-trade risk budget, remaining total exposure, daily-loss headroom, and drawdown headroom.

If a check fails, the guard latches `RISK_PAUSE`. A later healthy snapshot does not resume operation by itself. Reset requires all three explicit confirmations: operator acknowledgement, broker reconciliation, and healthy data. This module does not close positions or place orders.

## 3. Kill switches

Immediately enter `RISK_PAUSE` for:

- stale tick stream;
- data gap beyond threshold;
- symbol mismatch;
- API authentication failure;
- broker state unknown;
- order placement timeout;
- fill mismatch;
- daily loss breach;
- max drawdown breach;
- consecutive-loss breach;
- spread or slippage threshold breach.

Only a reconciled manual or tested automated recovery action may return to `RUNNING`. The implemented risk guard requires explicit reset conditions and does not implement a provider connection or state reconciliation itself.

## 4. Kelly use

Kelly is optional and must not replace fixed risk controls.

Full Kelly can create severe drawdowns. If used:

- estimate win probability and win/loss payoff separately;
- use walk-forward data;
- apply a conservative fractional value;
- cap quantity by equity risk and contract limits;
- reject unstable estimates.

## 5. Exposure model

The system must track:

- gross notional;
- net notional;
- unrealized P&L;
- realized P&L;
- margin;
- open position count;
- allowed risk budget;
- used risk budget.

For synthetic indices, do not assume conventional market-session risks. Model the 24/7 availability and provider-specific execution risk.

## 6. Disconnection behavior

On disconnect:

1. cancel local signal generation;
2. enter `DISCONNECTED`;
3. stop opening positions;
4. attempt reconciliation;
5. preserve the latest known broker state;
6. do not close and reopen based on stale data.

If reconciliation cannot prove broker position state, preserve the conservative risk pause.
