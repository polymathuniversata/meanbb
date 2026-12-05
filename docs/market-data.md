# Market Data Contract

## 1. Data source

Primary source: Deriv WebSocket API. The current optional read-only adapter
supports public symbol listing and bounded `ticks_history` retrieval; see
[deriv-api.md](deriv-api.md) for the pinned schema revision, the verified
`1HZ75V` symbol, endpoint-override behavior, and observed response caps.

Request categories:

- `active_symbols` for instrument resolution;
- `ticks_history` for historical replay and research;
- `ticks` for live spot updates.

The API and instrument availability must be verified in the target account before implementation. Public verification so far covers symbol identity and 1-second tick spacing only; account availability, live subscription behavior, and reconnect semantics remain unverified.

## 2. Candidate tick schema

Every normalized tick should contain:

| Field | Type | Rule |
| --- | --- | --- |
| epoch_ms | integer | UTC epoch milliseconds |
| epoch_source | integer/string | Deriv epoch seconds converted consistently |
| symbol | string | exact resolved API symbol |
| bid | decimal | normalized bid if available |
| ask | decimal | normalized ask if available |
| quote | decimal | canonical provider quote |
| receive_epoch_ms | integer | local receipt time |
| sequence | string/integer | optional source identifier |

Do not store floating-point prices as floats for calculations. Normalize to a fixed-decimal representation.

## 3. Tick subscriptions

The live stream must subscribe to one canonical symbol at a time.

**As-built status (2026-12-04):** no subscription path is implemented. The
adapter requests bounded historical ranges and writes tick CSV;
`BarAggregator` then deduplicates, rejects out-of-order ticks, and records
gaps during aggregation and replay.

On receipt:

1. validate symbol;
2. validate timestamp;
3. reject duplicate epoch/tick pairs;
4. reject backward timestamps;
5. update last-seen timestamp;
6. insert into the time-series store;
7. aggregate a completed bar.

Multiple identical quotes at the same epoch are valid ticks only if the source sequence proves distinct; otherwise deduplicate.

## 4. Historical candles

Deriv's historical candle endpoint may return at least 60-second granularity. It must not be assumed to offer native 1-second candles.

For a 1-second strategy:

- preferred: historical `ticks` replay;
- alternative: provider-supported 1-second service if explicitly available;
- forbidden: interpolating 60-second candles into 1-second bars.

Each accepted local bar must document whether it was created from raw ticks or a provider candle.

## 5. Bar contract

```text
symbol
interval_seconds
open_epoch_ms
close_epoch_ms
open
high
low
close
tick_count
first_tick_epoch_ms
last_tick_epoch_ms
is_closed
source
quality
gap_before_bars
```

Bars close at a fixed UTC boundary. A bar is closed only after that boundary has elapsed. No signal may be generated while `is_closed` is false.

The initial pure aggregator accepts nondecreasing event timestamps, groups ticks into half-open UTC intervals `[open, close)`, and never creates synthetic empty bars. A tick at an interval boundary belongs to the new bar. Closed bars are immutable; late ticks for closed intervals are rejected.

Duplicate detection uses `(event timestamp, quote)` unless the provider supplies a sequence ID, in which case it uses `(event timestamp, sequence ID)`. Distinct quotes with an identical event timestamp are retained in arrival order. Historical replay must preserve provider order for equal timestamps.

Each bar records the number of missing interval buckets immediately before it. A quality gate blocks strategy evaluation if the latest observed gap exceeds the configured threshold. Stream freshness is based on local receipt time, not provider event time.

**As-built status (2026-12-04):** `Bar` implements `symbol`,
`interval_ms`, `open_epoch_ms`, `close_epoch_ms`, OHLC, `tick_count`,
`first_tick_epoch_ms`, `last_tick_epoch_ms`, `is_closed`, `source`, and
`gap_before_bars`. It has no `quality` field, and `Tick` has no
`epoch_source`. Quality is reported separately by `BarAggregator.quality()`
as a `DataQualityStatus`, which no caller currently invokes.

The aggregator is a deterministic core component only. It does not open a Deriv connection, resolve symbols, or authorize trading.

### Offline CSV preparation

`meanbb aggregate-ticks INPUT.csv OUTPUT.csv --symbol SYMBOL` imports normalized
ticks in file order, validates the header and values, and aggregates the final
bar only after its interval boundary. The required header is
`symbol,epoch_ms,quote,receive_epoch_ms`; optional fields are `bid,ask,sequence`.
Bid and ask must be provided together. Timestamps are UTC epoch milliseconds,
and quote values are parsed as `Decimal`. The output contains closed OHLC bars
with their interval boundaries, tick counts, gap counts, and `raw_ticks` source
marker. No empty bars are synthesized. This offline tool does not verify the
instrument symbol, fetch data, or infer missing ticks.

`meanbb inspect-bars BARS.csv AUDIT.json --symbol SYMBOL` records the input
file's SHA-256 digest and byte size, symbol/interval, UTC epoch range, bar
count, missing intervals and maximum gap, observed-span coverage, tick-count
range, and bar-source labels. Coverage is calculated only from the first
observed bar through the last observed bar; it cannot detect missing data before
or after the file's range. A digest makes a file reproducibly identifiable but
does not validate its provider or establish that the source is complete.

### Gap filling

`meanbb fill-bar-gaps BARS.csv FILLED.csv --symbol SYMBOL` is the only
accepted gap policy: it inserts synthetic flat bars (`source`
`forward_fill`, `tick_count` 0) for missing intervals and resets the following
real bars' `gap_before_bars` to 0. The transform is explicit, offline, and
fully visible in audit `bar_sources`; it fabricates prices and must be
documented in any report that uses it. See [mt5.md](mt5.md) for the verified
MT5 feed that motivates this policy.

## 6. No look-ahead rules

The indicator at UTC second `t` may use only:

- raw data received before or at bar close;
- completed bars whose close timestamp is <= `t`;
- configuration and model parameters fit on strictly earlier training data.

The entry engine must receive `effective_fill_time` separately from the signal-bar close time.

## 7. Data quality gates

Trading is suspended when:

- tick age exceeds 5 seconds initially, pending calibration;
- 1-second bar gaps exceed 5 seconds;
- quote, bid, or ask is missing when required;
- bid > ask;
- price is non-finite or non-positive;
- duplicate/timestamp anomalies exceed threshold;
- reconstructed ticks disagree with provider bars beyond tolerance.

All thresholds must be configurable and tested.

## 8. Storage

Recommended entities:

- tick
- bar
- signal
- order_intent
- order
- fill
- position
- strategy_snapshot
- risk_event
- backtest_run

Each live decision snapshot must include:

- symbol;
- strategy version;
- parameter set hash;
- latest bar timestamp;
- indicator values;
- data quality state;
- risk state.

**As-built status (2026-12-04):** no storage layer exists. Ticks, bars, and
reports are plain CSV/JSON files written by CLI commands; there are no
signal, order, fill, position, risk-event, or snapshot entities.
