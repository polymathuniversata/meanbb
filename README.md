# MeanBB

Research scaffold for studying closed-bar mean reversion with Bollinger Bands on Deriv Volatility 75 (1s).

**Research only. Public read-only market-data calls are supported; authenticated account access, order execution, and live-trading capability are not implemented.**

Current phase: Sprint 16 — beta release for testing (`0.1.0b1`). See the
[Agile plan](docs/agile-plan.md).

## Beta build (0.1.0b1)

`0.1.0b1` is the first packaged beta for outside testing. Build it from this
checkout and install the wheel:

```powershell
python -m pip install -e ".[dev]"
python -m build
python -m venv .venv-beta
.\.venv-beta\Scripts\Activate.ps1
python -m pip install dist\meanbb-0.1.0b1-py3-none-any.whl
meanbb --version
```

Testers without a checkout can install the published beta wheel directly from
the GitHub pre-release:

```powershell
python -m venv .venv-beta
.\.venv-beta\Scripts\Activate.ps1
python -m pip install https://github.com/polymathuniversata/meanbb/releases/download/0.1.0b1/meanbb-0.1.0b1-py3-none-any.whl
meanbb --version
```

Testers should follow [docs/beta-release.md](docs/beta-release.md) for the
install options, the ten-minute smoke test, known limitations, and what to
report. `0.1.0b1` is a pre-release: install the wheel file directly or use
`pip install --pre`. Release history is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Python 3.11, 3.12, or 3.13 (all three pass the test suite)
- Install the project and development tools:

  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  python -m pip install -e ".[dev]"
  ```

- Run tests: `python -m pytest` (187 tests; use the project interpreter, e.g.
  `.venv\Scripts\python.exe -m pytest`, because the research tests import
  `statsmodels`)
- Check style: `ruff check .`
- Format check: `ruff format --check .`
- Show package version: `python -m meanbb --version`
- Aggregate normalized tick CSV into closed-bar CSV:

  ```powershell
  meanbb aggregate-ticks ticks.csv bars.csv --symbol YOUR_VERIFIED_SYMBOL
  ```

  Tick CSV requires `symbol,epoch_ms,quote,receive_epoch_ms`; optional columns
  are `bid,ask,sequence` (bid and ask must be supplied together). Prices are
  parsed as decimals. This command only transforms local files; it does not
  connect to Deriv or verify the symbol.
- Replay closed-bar CSV into a research-only JSON report:

  ```powershell
  meanbb backtest-bars bars.csv report.json --symbol YOUR_VERIFIED_SYMBOL
  ```

  The command exposes the strategy period, band multiplier/denominator,
  entry/stop thresholds, holding time, fill delay, and point-based costs as
  explicit flags. Replay rejects gaps pending a documented gap policy. Reports
  are descriptive, leave open positions and pending entries explicit, and do
  not establish profitability.
- Run fixed walk-forward validation and report every predefined sensitivity
  and cost-stress scenario:

  ```powershell
  meanbb validate-bars bars.csv validation.json --symbol YOUR_VERIFIED_SYMBOL --train-size 10000 --validation-size 2000
  ```

  `--step-size`, `--purge-bars`, and `--embargo-bars` configure chronological
  folds. The report retains no-trade and incomplete windows and does not rank
  scenarios.
- Optionally require statistical mean-reversion evidence before any replay
  entry:

  ```powershell
  meanbb backtest-bars bars.csv report.json --symbol YOUR_VERIFIED_SYMBOL --mean-reversion-gate
  ```

  The gate is opt-in and is evaluated only at Bollinger entry crossings, using
  only closes at or before that bar. `--regime-window`, `--regime-max-lag`,
  `--regime-significance`, `--regime-min-half-life-seconds`, and
  `--regime-max-half-life-seconds` configure it. It is a research
  precondition, not evidence of profitability, and the report gains a
  `regime_gate` object.
- Compare the gate and expectancy against synthetic controls (optional):

  ```powershell
  meanbb control-suite bars.csv controls.json --symbol YOUR_VERIFIED_SYMBOL --shuffles 40
  ```

  Replays the observed series beside seeded OU (30s/120s half-life),
  random-walk, and shuffled-return controls with identical settings. The
  suite applies the gate by default; `--no-regime-gate` replays every
  crossing while still reporting the gate's candidate and eligible counts,
  so a blocking gate still yields an observed traded expectancy and a
  shuffle percentile. The shuffled percentile is a descriptive rank, not a
  test of significance.
- Audit a closed-bar file's observed-span coverage and byte-level identity:

  ```powershell
  meanbb inspect-bars bars.csv audit.json --symbol YOUR_VERIFIED_SYMBOL
  ```

  The SHA-256 digest identifies the exact input bytes, not provider authenticity.
- Fill missing bar intervals with marked synthetic bars (explicit gap policy):

  ```powershell
  meanbb fill-bar-gaps bars.csv bars_filled.csv --symbol YOUR_VERIFIED_SYMBOL
  ```

  Filled bars carry `source=forward_fill` and `tick_count=0`; provenance stays
  visible in audit output.
- Optional MT5 provider (Windows, local terminal, demo account): list symbols
  and fetch deeper tick history including bid/ask:

  ```powershell
  python -m pip install -e ".[mt5]"
  meanbb mt5-symbols --search "Volatility 75"
  meanbb fetch-mt5-ticks ticks.csv --symbol "Volatility 75 (1s) Index" --start-epoch-seconds START --end-epoch-seconds END
  ```

  See [MT5 provider notes](docs/mt5.md).
- Summarize bid/ask spread from a tick CSV to inform cost assumptions:

  ```powershell
  meanbb spread-stats ticks.csv spread.json --symbol YOUR_VERIFIED_SYMBOL
  ```
- List public Deriv symbols, then fetch public ticks to normalized CSV (no
  account token or trading API is used):

  ```powershell
  meanbb deriv-symbols --search "Volatility 75"
  meanbb fetch-deriv-ticks ticks.csv --symbol SYMBOL_FROM_RESPONSE --count 5000
  meanbb fetch-deriv-history range.csv --symbol SYMBOL_FROM_RESPONSE --start-epoch-seconds START --end-epoch-seconds END
  ```

  Public symbol results are not account-specific. Set `DERIV_APP_ID` or use
  `--app-id`; the default testing app ID is 1089. History is paged sequentially
  in 5,000-tick maximum batches; completeness cannot be independently proven
  from the response schema. See [Deriv API integration](docs/deriv-api.md).

## Documentation

Start with the [offline quickstart](docs/quickstart.md) to run the data and
research workflow. See [docs/README.md](docs/README.md) for product
requirements, strategy and risk rules, API assumptions, research sources, and
the sprint backlog.

## As-built status

This section records what the code implements as of 2026-12-04, distinct from
the specifications in `docs/`:

- Live Deriv data: public `active_symbols` and bounded `ticks_history` fetches
  only. A live public `active_symbols` call returned `1HZ75V`, and a 12-hour
  public tick fetch produced 43,201 one-second bars with no gaps.
- Not implemented: account authentication, live tick subscriptions,
  reconnect/resubscribe, a tick store, order placement, and any demo or live
  trading path.
- Replay entries and exits fill at the first bar at or after the signal
  close plus `entry_delay_ms`, never at the signal bar's close;
  `inspect-bars` coverage is bounded to the observed file endpoints.
- The optional control suite compares the observed series with synthetic OU,
  random-walk, and shuffled-return controls, but idealized controls cannot
  prove an edge.
- Twelve CLI commands: `aggregate-ticks`, `backtest-bars`, `validate-bars`,
  `control-suite`, `inspect-bars`, `spread-stats`, `fill-bar-gaps`,
  `deriv-symbols`, `fetch-deriv-ticks`, `fetch-deriv-history`, and the
  optional `mt5-symbols` and `fetch-mt5-ticks` pair.
