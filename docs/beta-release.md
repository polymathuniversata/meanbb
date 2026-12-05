# Beta Release for Testing

`0.1.0b1` is the first packaged beta. It replays closed-bar mean-reversion
experiments on Deriv Volatility 75 (1s) data and keeps its reports explicit
about costs, open positions, and data coverage. It cannot connect to an
account, place orders, or trade.

## What this beta is for

We want testers to answer three questions:

1. Does the documented workflow run end to end on a machine that is not the
   author's: install, public fetch, aggregate, audit, replay, validate,
   controls?
2. Do the reports say something wrong or misleading, especially about open
   positions, pending exits, gaps, and costs?
3. Are the flags and defaults usable without reading the source?

Strategy profitability is **not** a beta question. Zero-cost replays of real
data show negative expectancy ([backtest-protocol.md](backtest-protocol.md)
section 7). "It loses money" is the expected result; "the numbers are wrong"
is the bug we want reported.

## Install

Python 3.11, 3.12, or 3.13 is required (`>=3.11,<3.14`); the full suite
passes on all three, and the CI workflow runs it on each. Nothing else is
needed for the offline and public-data workflow.

### From the GitHub pre-release (no checkout needed)

Example: https://github.com/polymathuniversata/meanbb/releases/tag/0.1.0b1

```powershell
python -m venv .venv-beta
.\.venv-beta\Scripts\Activate.ps1
python -m pip install https://github.com/polymathuniversata/meanbb/releases/download/0.1.0b1/meanbb-0.1.0b1-py3-none-any.whl
meanbb --version
```

This path needs no repository checkout and no PyPI publication, so it works
while the CI workflow is still blocked. Use the tag `0.1.0b1` in the URL to pin
the beta; the matching `.tar.gz` is attached to the same release.

### From the wheel

If you already have the download or the build output, install the file directly:

```powershell
python -m venv .venv-beta
.\.venv-beta\Scripts\Activate.ps1
python -m pip install meanbb-0.1.0b1-py3-none-any.whl
meanbb --version
```

`meanbb --version` must print `0.1.0b1`. Because this is a PEP 440
pre-release, a bare `pip install meanbb` will not select it once a final
release exists; install the wheel file, or pass `--pre`.

### From a checkout

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
meanbb --help
```

The checkout path also gives you `pytest`, `ruff`, and `python -m build`, so
you can run the test suite and produce the wheel yourself.

### Optional extras

- `pip install -e ".[mt5]"` adds the read-only MetaTrader 5 provider. It needs
  Windows, an installed terminal, and a logged-in account; it is not required
  for anything else.
- The package itself has no platform-specific code outside that extra, but the
  documented and tested platform is Windows.

## Ten-minute smoke test

Run this in an empty directory. Every command is one line; use a symbol that
`deriv-symbols` actually returns on your connection.

```powershell
mkdir beta-check
cd beta-check

meanbb deriv-symbols --search "Volatility 75"
meanbb fetch-deriv-ticks ticks.csv --symbol 1HZ75V --count 2000
meanbb aggregate-ticks ticks.csv bars.csv --symbol 1HZ75V
meanbb inspect-bars bars.csv audit.json --symbol 1HZ75V
meanbb backtest-bars bars.csv report.json --symbol 1HZ75V
meanbb validate-bars bars.csv validation.json --symbol 1HZ75V --train-size 500 --validation-size 250
meanbb control-suite bars.csv controls.json --symbol 1HZ75V --shuffles 3
meanbb control-suite bars.csv controls_ungated.json --symbol 1HZ75V --shuffles 3 --no-regime-gate
```

On the public options endpoint (`DERIV_WS_URL`), pages cap at about 2,000
ticks, so `--count 2000` is the right size. If the fetch fails with a network
error, record it and continue with any bar CSV you already have: every command
after `aggregate-ticks` is offline.

### What a correct run looks like

| Check | Expected |
| --- | --- |
| `meanbb --version` | `0.1.0b1` |
| `inspect-bars` JSON | `"status": "data_quality_audit"`, `"profitability_claim": false`, a `data_audit` object with `bar_count`, `observed_span_coverage_fraction`, `missing_intervals`, and a `sha256` |
| `backtest-bars` JSON | `"status": "research_only"`, `"profitability_claim": false`, `bar_count` equal to the audited count, `config`, `performance`, `accounting`, `incomplete`, `trades` |
| `backtest-bars` with `--mean-reversion-gate` | the same report plus a `regime_gate` object with candidate, eligible, and blocked counts |
| `validate-bars` JSON | `"status": "research_only"`, a `split` object, `parameter_scenarios`, `cost_scenarios`; no scenario is selected or ranked |
| `control-suite` JSON | `"status": "research_only"`, `gate_enabled`, `arms`, `shuffle_null`, and `observed_expectancy_percentile`. The gate is applied by default; a `null` percentile in gated mode is a valid result, not a crash, and `--no-regime-gate` replays every crossing to report an observed traded expectancy and a percentile anyway |
| Any report | `"profitability_claim": false`; a nonzero `incomplete.open_position_side` is reported, not hidden |

Reference measurements on the author's files, for orientation only — your
numbers will differ with your data, costs, and flags: 2,000 bars produce about
64 trades with expectancy near -0.28 points at zero costs; 43,201 bars produce
about 1,565 trades with expectancy near -0.05. The gate blocked every entry on
the 2,000-bar file (113 candidate crossings, 0 eligible, `null` percentile);
with `--no-regime-gate` the same file gave 64 observed trades at -0.278 points
expectancy and a percentile of 0 over 3 shuffles.

## Known limitations

- No account authentication, order placement, live subscriptions, reconnects,
  or persistent tick storage.
- Default cost flags are zero. Zero costs are not a realistic assumption; set
  `--spread-points`, `--slippage-points`, and `--commission-points` before
  interpreting any expectancy.
- Replay re-validates the whole growing close list on each bar, so run time
  grows quadratically: a 43,201-bar file takes about 15 minutes.
- The control suite is descriptive. It applies the gate by default; the gate
  blocked every crossing on the 2,000-bar sample, so that run reported 0
  observed and 0 shuffled trades, 40 and 23 trades for the two OU arms, 9 for
  the random walk, and a `null` percentile. `--no-regime-gate` bypasses the
  gate and reports an observed traded expectancy and a percentile on the same
  file (64 trades, -0.278 points, percentile 0 of 3 shuffles), but that is a
  comparison, not a gate result. Idealized controls and an empirical
  percentile cannot prove an edge. The suite has not been run against the
  43,201-bar file.
- The regime gate runs in-sample only; it has no out-of-sample validation.
- Public range completeness cannot be independently proven from the Deriv
  response schema. `fetch-deriv-history` relies on short pages marking the end
  of the range.
- Gaps abort replay by design. `fill-bar-gaps` inserts synthetic
  `forward_fill` bars, which are marked in the audit, not real data.

## Reporting a finding

Send the release owner:

- the exact command line and the `meanbb --version` output;
- your OS and `python --version`;
- the report JSON, or the error text if the command failed;
- the `data_audit.sha256` of the input file, so the run is reproducible;
- what you expected and what happened.

Please avoid attaching raw tick files unless asked; they are large and may
carry provider terms.

## Release checklist (release owner)

Run from the checkout before handing out a build:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m build
```

Then confirm the artifact, not just the source tree:

1. `dist/meanbb-0.1.0b1-py3-none-any.whl` and the matching `.tar.gz` exist.
2. A clean virtual environment installs the wheel and `meanbb --version`
   prints `0.1.0b1`.
3. The smoke test above runs in that clean environment.
4. `dist/` is gitignored, and no tick/bar CSV, report, or `.env` is inside
   the wheel or sdist.
5. The version appears consistently in `pyproject.toml`, `meanbb.__version__`,
   `CHANGELOG.md`, and this document; `tests/test_package_metadata.py` guards
   the first two.

Beta builds are for testing only. They are not a promotion decision, and the
promotion gate in [implementation-plan.md](implementation-plan.md) still
applies.
