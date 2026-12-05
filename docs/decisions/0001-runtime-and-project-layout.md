# ADR 0001: Runtime and Project Layout

- Status: Accepted for the initial research implementation
- Date: 2026-11-24
- Sprint: 1

## Context

The repository currently contains documentation only. The first implementation needs a runtime suited to quantitative research, deterministic calculations, testing, and Deriv WebSocket integration. The local environment provides Python 3.13.14.

## Decision

- Use **Python 3.13**, with the supported minor version pinned in project metadata.
- Use the standard `venv` and `pip` workflow initially; declare project metadata and dependency groups in `pyproject.toml`.
- Keep runtime dependencies small. Add numerical/statistical packages only when their use is defined and their outputs are tested.
- Use a `src` layout and separate provider adapters from deterministic strategy and research code.
- Use `pytest` for tests and `ruff` for formatting/linting.
- Keep secrets in environment variables or an untracked local configuration; never put tokens in code, fixtures, logs, or documentation.
- Do not add a persistence service, web UI, or live-order path until a story requires it.

## Proposed source layout

```text
pyproject.toml
src/
  meanbb/
    config/
    data/
    deriv/
    indicators/
    strategy/
    research/
    backtest/
    risk/
    cli.py
tests/
  unit/
  integration/
  fixtures/
```

The strategy and indicator modules should be deterministic and independent of network I/O. Deriv WebSocket handling belongs in `deriv/`; storage and replay adapters belong in `data/`. The exact modules may be adjusted when implementation begins, without changing these boundaries.

## Consequences

- Python 3.13.14 is available locally and the initial package scaffold uses that interpreter range.
- Third-party numerical/statistical packages remain unselected; compatibility must be verified when those dependencies are introduced.
- The package uses `pyproject.toml` with development tools in an optional dependency group.
- Keep prices in a decimal-safe representation and timestamps in UTC epoch form.
- Network-dependent tests must use fixtures or mocks by default; live API tests are explicit and demo-only.

## Alternatives considered

- **JavaScript/TypeScript:** viable for WebSocket applications, but Python is a better initial fit for statistical research and time-series analysis.
- **Notebook-first implementation:** useful for exploration but less suitable as the source of reusable, tested strategy logic.
- **Large framework up front:** rejected because the repository has no running product requirements that justify it.

## As-built note (2026-12-04)

The implemented layout is:

```text
src/meanbb/{backtest,data,indicators,providers,research,risk,strategy}/, cli.py
tests/{backtest,data,indicators,providers,research,risk,strategy}/, test_cli.py
```

`deriv/` shipped as `providers/`, there is no `config/` package, and tests
are organized by subsystem instead of `tests/unit` and `tests/integration`.
The boundary between provider adapters and deterministic strategy code holds.

## Amendment (2026-12-05)

The initial pin to Python 3.13 excluded most external testers. The supported
range is now `>=3.11,<3.14`. The full suite (187 tests) passes on CPython
3.11.18, 3.12.16, and 3.13.14 with resolved runtime dependencies, and the CI
matrix is configured to run all three on `windows-latest`. No 3.12- or 3.13-only syntax or standard-library
API is used; `enum.StrEnum` (Python 3.11) is the newest feature the code
requires, which sets the floor. Everything else in this decision stands, except
the Python 3.13 pin in Decision and the local-interpreter note in Context,
which this amendment supersedes.
