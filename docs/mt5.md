# MetaTrader 5 Data Provider

Read-only historical market data from a local MetaTrader 5 terminal. This is
a separate, optional path alongside the Deriv WebSocket API; it does not
replace it and shares the same normalized tick CSV contract downstream.

## Requirements

- Windows with the MetaTrader 5 terminal installed (`terminal64.exe`).
- The `MetaTrader5` Python package: `python -m pip install -e ".[mt5]"`.
- A running, logged-in terminal session. The provider calls
  `mt5.initialize()` when no terminal is attached and fails closed if login
  is absent. On the development machine this is a **Deriv-Demo** account.
- Exact MT5 symbol names (for example `Volatility 75 (1s) Index`), which
differ from Deriv API codes (`1HZ75V`).

## Commands

```powershell
meanbb mt5-symbols --search "Volatility 75"
meanbb fetch-mt5-ticks ticks.csv --symbol "Volatility 75 (1s) Index" --start-epoch-seconds START --end-epoch-seconds END
```

`mt5-symbols` prints the logged-in account (`login`, `server`, `trade_mode`,
`currency`) and matching symbol records. `fetch-mt5-ticks` writes the same
normalized tick CSV as the Deriv fetch commands, including `bid` and `ask`
columns that the Deriv API does not provide. The output file must not already
exist.

## Tick mapping

- `epoch_ms` = tick `time_msc` (millisecond precision).
- `quote` = tick `last` when positive, otherwise the bid/ask midpoint. The
  Volatility 75 (1s) Index reports `last = 0`, so its quote is the midpoint.
- `bid`/`ask` are always recorded when present.
- `receive_epoch_ms` is local receipt time; historical pulls stamp all rows
  with the fetch time.

## Verified behavior (2026-12-04, Deriv-Demo)

- `Volatility 75 (1s) Index` and `Volatility 75 Index` are both listed and
  visible; the 1s variant ticks roughly once per second.
- `copy_ticks_range` returned ~85,500 ticks for a 24-hour range in a single
  call and ~599,000 ticks for 168 hours, far exceeding the Deriv public
  endpoint's ~2,000-tick response cap.
- Observed coverage was ~99% of seconds: about 1% of 1-second buckets have
  no tick (max observed gap 4 bars over 24h). The feed is not gap-free.
- Spread is fixed at **1.22 price units** on Volatility 75 (1s) Index across
  a 24-hour sample (85,571 ticks, min=median=mean=p90=max=1.22). Measure it
  yourself with `spread-stats` before choosing `--spread-points`.

## Cost estimation

```powershell
meanbb spread-stats ticks.csv spread.json --symbol "Volatility 75 (1s) Index"
```

Reports min/median/mean/p90/max ask-bid spread in absolute price units from
a normalized tick CSV. Feed a chosen statistic into `backtest-bars
--spread-points`. Slippage and commission are not derivable from this data;
leave them explicit and document the assumption.

## Gap policy: forward fill

MT5 data is not gap-free, and the replay engine rejects bars with
`gap_before_bars > 0`. The explicit, opt-in policy is `fill-bar-gaps`:

```powershell
meanbb fill-bar-gaps bars.csv bars_filled.csv --symbol "Volatility 75 (1s) Index"
```

Each missing interval becomes a synthetic bar with OHLC equal to the last
observed close, `tick_count` 0, and `source` `forward_fill`; real bars that
followed a gap have `gap_before_bars` reset to 0. `inspect-bars` and replay
reports expose the mixed `bar_sources`, so imputed data is always visible.
Forward-filled bars fabricate flat prices: results computed on filled data
are descriptive only and must not be compared directly against gap-free
Deriv API results without acknowledging the difference.

## Boundaries

- No orders, positions, or account mutations are implemented or permitted.
- `trade_mode` in `mt5-symbols` output identifies demo vs real; research
  commands should only run against demo.
- MT5 history depth is broker-controlled; depth beyond ~1 week was not
  verified.
