# Offline Research Quickstart

This application is a research tool with optional public, read-only Deriv
market-data calls. It does not authenticate to an account, accept account
credentials, place orders, or provide trading automation.

Testing a packaged beta wheel rather than an editable checkout? Start with
[beta-release.md](beta-release.md) for install options, the smoke test, and
the known limitations.

## Windows PowerShell setup

Use Python 3.11, 3.12, or 3.13 and run commands from the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
meanbb --help
```

If PowerShell blocks activation, use
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, activate, and
continue. Install Python dependencies from this project only.

## Discover and fetch public market data

Symbol discovery and tick history use Deriv's unauthenticated public
WebSocket API:

```powershell
meanbb deriv-symbols --search "Volatility 75"
```

`deriv-symbols` has no required flags; `--search` filters results.
These public results are not account-specific and do not prove that a symbol
is available to a particular account. `1HZ75V` was publicly confirmed on
2026-12-01 as "Volatility 75 (1s) Index" but still requires account-level
verification before trading decisions; use the exact API `symbol` returned by
this command.

Set an application ID through `DERIV_APP_ID` or `--app-id`:

```powershell
$env:DERIV_APP_ID = "1089"
meanbb fetch-deriv-ticks ticks.csv --symbol 1HZ75V --count 2000
```

`fetch-deriv-ticks` requires an output path and `--symbol`.
`--count` accepts 1–5,000; 5,000 is the conservative data cap. Optional flags
are `--start-epoch-seconds`, `--end-epoch-seconds`, and
`--timeout-seconds` (default 15). The output file must not already exist.
No API token is accepted or sent. The default testing app ID is `1089`.

### Endpoint override

The default WebSocket endpoint is
`wss://ws.derivws.com/websockets/v3?app_id=<APP_ID>`. If it is unreachable
(observed HTTP 520), point all Deriv commands at the public options endpoint:

```powershell
$env:DERIV_WS_URL = "wss://api.derivws.com/trading/v1/options/ws/public"
```

This endpoint serves the same JSON protocol for `active_symbols` and
`ticks_history`, but caps each response at about 2,000 ticks regardless of
the requested count.

To fetch a larger explicit epoch range, use bounded sequential pages:

```powershell
meanbb fetch-deriv-history ticks.csv --symbol 1HZ75V --start-epoch-seconds START --end-epoch-seconds END --page-size 2000
```

Both endpoints are inclusive Unix epoch seconds. `--page-size` accepts
2–5,000 and defaults to 5,000; on the public options endpoint use 2000 or
smaller, because a short page is treated as the final page. `--max-pages`
defaults to 1,000. The client rejects ambiguous same-second boundaries and
will not guess how to merge them. Deriv's response schema does not provide an
independent total count or range coverage proof: when a page contains fewer
rows than requested, the helper relies on the API returning the complete
available result for that request. Treat fetched range completeness as
unverified until cross-checked against provider documentation or an
independent source. Large requests are sequential and may take time or
encounter rate limits; there are no automatic retries.

## MetaTrader 5 data (optional, Windows)

With the MT5 terminal installed and logged in (demo account), install the
optional extra and use the local provider:

```powershell
python -m pip install -e ".[mt5]"
meanbb mt5-symbols --search "Volatility 75"
meanbb fetch-mt5-ticks ticks.csv --symbol "Volatility 75 (1s) Index" --start-epoch-seconds START --end-epoch-seconds END
```

This writes the same normalized tick CSV (with `bid`/`ask`) as the Deriv
commands. MT5 history is deeper but not gap-free (~1% of seconds missing);
run `fill-bar-gaps` before replay if gaps must be resolved, and note that
filled bars are synthetic. See [mt5.md](mt5.md).

## Create and audit bars

The fetched normalized tick CSV can be converted offline:

```powershell
meanbb aggregate-ticks ticks.csv bars.csv --symbol VERIFIED_API_CODE
```

Both input and output paths and `--symbol` are required.
`--interval-ms` defaults to 1,000 milliseconds. The input needs
`symbol,epoch_ms,quote,receive_epoch_ms`; `bid,ask,sequence` are optional,
with bid and ask supplied together.

Audit the resulting closed bars without replaying a strategy:

```powershell
meanbb inspect-bars bars.csv audit.json --symbol VERIFIED_API_CODE
```

Both paths and `--symbol` are required. Coverage is limited to the first and
last observed bar, and the SHA-256 identifies the exact file bytes rather than
provider authenticity or completeness.

## Replay bars

Run an offline research replay:

```powershell
meanbb backtest-bars bars.csv report.json --symbol VERIFIED_API_CODE
```

Both paths and `--symbol` are required. Replay rejects gaps and does not
impute missing bars. The report explicitly records open positions and pending
entries rather than silently including them in realized results.

Strategy flags include `--period`, `--multiplier`, `--ddof`, `--entry-z`,
`--stop-z`, `--max-holding-ms`, and `--entry-delay-ms`.
Point-cost flags are `--spread-points`, `--slippage-points`, and
`--commission-points`. Defaults are research defaults and all costs default
to zero. Zero costs are not a realistic-cost assumption: use an instrument and
contract-appropriate spread, slippage, and commission model. The report is
research-only and makes no profitability claim.

## Run walk-forward validation

```powershell
meanbb validate-bars bars.csv validation.json --symbol VERIFIED_API_CODE --train-size 10000 --validation-size 2000
```

Both paths, `--symbol`, `--train-size`, and `--validation-size` are required.
`--step-size` defaults to the validation size; `--purge-bars` and
`--embargo-bars` default to zero. The command reports fixed sensitivity and
1.5×/2× cost scenarios in chronological folds, but does not rank or optimize
them. Gaps remain rejected, no data is imputed, and no-trade/incomplete windows
remain visible. Results do not establish profitability or justify live trading.

## Optional mean-reversion gate

The ADF and OU half-life gate is opt-in and needs at least 1,000 closed
bars:

```powershell
meanbb backtest-bars bars.csv report.json --symbol VERIFIED_API_CODE --mean-reversion-gate
```

`--regime-window` (default 1,000), `--regime-max-lag` (10),
`--regime-significance` (0.05), `--regime-min-half-life-seconds` (1), and
`--regime-max-half-life-seconds` (300) configure it, and the same flags
apply to `validate-bars`. The report gains a `regime_gate` object recording
candidate crossing bars, eligible bars, blocked bars, and counted block
reasons. It blocks entries; it does not rank or approve anything.

## Optional control suite

```powershell
meanbb control-suite bars.csv controls.json --symbol VERIFIED_API_CODE --shuffles 20 --seed 0
```

Both paths and `--symbol` are required. The suite replays the observed
series beside seeded synthetic OU processes at 30-second and 120-second
half-lives, a seeded random-walk series, and shuffled-return series, all
with the same strategy and gate settings from the replay flags. It reports
each arm's candidate/eligible crossings, trade count, expectancy, and profit
factor, plus the shuffled expectancy range and the observed expectancy's
empirical percentile. The suite applies the gate by default;
`--no-regime-gate` replays every crossing while still reporting the gate's
candidate and eligible counts, so a blocking gate still yields an observed
traded expectancy and a percentile. Synthetic arms are idealized rather than observed
markets, shuffled returns destroy serial dependence, and the percentile is
not a significance test. Gaps remain rejected, and no result establishes
an edge or a profitable strategy.

## Safety boundaries

- Public fetch commands send no credentials. `deriv-symbols --token` is the
  only command that authorizes, and only for read-only symbol listing.
- Do not enter account details or trading secrets in source files, reports,
  or committed files; `.env` is gitignored.
- The application has no order execution capability.
