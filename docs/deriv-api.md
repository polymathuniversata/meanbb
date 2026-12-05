# Deriv API Integration

## 1. Official references

- Developer documentation: https://developers.deriv.com/docs/
- API documentation repository: https://github.com/binary-com/deriv-api-docs
- Synthetic indices: https://deriv.com/markets/derived-indices/synthetic-indices
- Active symbols terminology: https://github.com/binary-com/deriv-api-docs/blob/master/docs/_terminology/trading/active-symbols/index.md
- Tick stream terminology: https://github.com/binary-com/deriv-api-docs/blob/master/docs/_terminology/trading/tick/ticks-stream/index.md
- Tick history terminology: https://github.com/binary-com/deriv-api-docs/blob/master/docs/_terminology/trading/tick/ticks-history/index.md

## 2. Transport

The current contract is a WebSocket API.

Requirements:

- explicit application ID;
- HTTPS/WSS secret handling;
- no credentials in source files;
- demo token separated from production token;
- connection timeout;
- heartbeat or ping/pong monitoring;
- exponential reconnect with jitter;
- max reconnect delay;
- resubscription verification.

## 3. Symbol discovery

Startup sequence:

1. open connection;
2. call `active_symbols`;
3. find the instrument using exact canonical data;
4. verify the symbol is active and tradeable;
5. subscribe to ticks;
6. begin bar aggregation only after a valid first tick.

The name `Volatility 75 (1s) Index` or a local display name must not be the sole machine key. `active_symbols` must provide the exact API symbol.

`1HZ75V` was confirmed on 2026-12-01 via a live public `active_symbols`
response (`underlying_symbol_name`: "Volatility 75 (1s) Index",
`exchange_is_open`: 1, `is_trading_suspended`: 0). This is public, not
account-authoritative; account availability still requires an authorized
`active_symbols` response.

On 2026-12-04 a public `ticks_history` fetch for `1HZ75V` returned 43,201
one-second ticks covering 12 hours with no gaps, which aggregated to 43,201
one-second bars (`raw_ticks`, one tick per bar). That confirms public data
service for the instrument; it does not establish account trading
availability.

## 4. Requests

### Tick history

Use `ticks_history` for historical data.

The implementation must record:

- exact symbol;
- start/end epochs;
- request style;
- count;
- returned timestamp range;
- data gaps;
- response latency;

Do not assume native 1-second candle support; the API schema needs to be verified before relying on candle responses.

### Live ticks

Use `ticks` for live spot updates.

Ignore or reject:

- stale subscriptions;
- symbols other than the resolved symbol;
- ticks older than the latest accepted tick;
- malformed values.

## 5. Trading methods

The precise proposal/buy response contract must be implemented from the pinned API schema version.

Requirements:

- demo account only until promotion;
- idempotent order intent;
- validate price, stake, multiplier, currency, and stop parameters;
- never use a live token in tests;
- reconcile proposal, buy, open position, and API notification responses;
- cancel or manage positions through explicitly defined API calls.

## 6. Error handling

No broad success fallback is allowed.

The system must classify:

- authentication failure;
- rate limit;
- symbol unavailable;
- malformed response;
- stale stream;
- order rejection;
- partial fill or unknown fill;
- disconnect during order placement;
- broker-state mismatch.

After any unknown trade state, the system enters `RISK_PAUSE` and must not place additional orders until reconciliation succeeds.

## 7. MCP assessment

The current assessment found third-party Deriv MCP projects, but no
Deriv-maintained server or session-connected Deriv tools were verified. The
identified read-only market MCP advertises candles from M1 through D1, which
does not provide this project's required 1-second tick history. A separate
third-party MCP mirror documents active-symbol and account-balance tools and
requires an API token; it is not approved for use with credentials.

Do not add an MCP dependency to the application based on these findings. Use
the documented WebSocket API for any future account-authoritative
`active_symbols` and `ticks_history` integration. See the [Deriv MCP
assessment](deriv-mcp-assessment.md) for the scope, sources, and decision.

## 8. Read-only public data adapter

The codebase now contains an optional read-only WebSocket adapter for the
unauthenticated `active_symbols` and `ticks_history` calls. Its schema contract
was checked against the Deriv API documentation repository at revision
[`6571f7210045a89a92c6cb699d5f93bb102b8ad5`](https://github.com/binary-com/deriv-api-docs/tree/6571f7210045a89a92c6cb699d5f93bb102b8ad5):

- [active_symbols request](https://github.com/binary-com/deriv-api-docs/blob/6571f7210045a89a92c6cb699d5f93bb102b8ad5/config/v3/active_symbols/send.json)
- [active_symbols response](https://github.com/binary-com/deriv-api-docs/blob/6571f7210045a89a92c6cb699d5f93bb102b8ad5/config/v3/active_symbols/receive.json)
- [ticks_history request](https://github.com/binary-com/deriv-api-docs/blob/6571f7210045a89a92c6cb699d5f93bb102b8ad5/config/v3/ticks_history/send.json)
- [ticks_history response](https://github.com/binary-com/deriv-api-docs/blob/6571f7210045a89a92c6cb699d5f93bb102b8ad5/config/v3/ticks_history/receive.json)
- [WebSocket connection example](https://github.com/binary-com/deriv-api-docs/blob/6571f7210045a89a92c6cb699d5f93bb102b8ad5/docs/core-concepts/websocket/index.md)

The adapter connects over `wss://ws.derivws.com/websockets/v3?app_id=...`,
uses request IDs and finite timeouts, validates response types and aligned
history arrays, and does not retry automatically. `deriv-symbols` calls
`active_symbols: "full"` and labels results as public/non-account-specific;
only an authenticated target-account response can resolve an account-specific
availability question. `fetch-deriv-ticks` requests tick style, converts
integer epoch seconds to UTC epoch milliseconds, preserves JSON decimal
precision, and writes normalized tick CSV without overwriting an existing
file. The command caps one fetch batch at 5,000 ticks as a conservative local
limit; this is a client safeguard, not a claim about Deriv's maximum.

`fetch-deriv-history` retrieves an explicit inclusive `[start, end]` range with
sequential pages of 2–5,000 ticks. It checks chronological ordering,
overlap identity, forward progress, and page bounds; ambiguous same-second
boundaries fail closed. There is no automatic retry. The response schema has no
total count or coverage indicator, so this client cannot independently prove
completeness when a page returns fewer items than requested; it relies on the
API's range response semantics in that case. No downloaded range should be
treated as complete without external verification.

### Observed endpoint behavior (verified 2026-12-01/04)

- The legacy endpoint `wss://ws.derivws.com/websockets/v3?app_id=...`
  consistently returned HTTP 520 during this period. The public options
  endpoint `wss://api.derivws.com/trading/v1/options/ws/public` serves the
  same JSON message format for `active_symbols` and `ticks_history`; select
  it with `DERIV_WS_URL`.
- On that endpoint a `ticks_history` response is capped at about 2,000 ticks
  regardless of the requested `count`. A request for 5,000 returned 2,000.
  Because the pagination helper treats a short page as the final page,
  `--page-size` must not exceed the observed cap: use `--page-size 2000` for
  range fetches against this endpoint.
- Verified fetch: `1HZ75V`, `[now-43200s, now]`, `--page-size 2000` returned
  43,201 ticks; aggregation produced 43,201 closed 1-second bars with zero
  gaps and 100% observed-span coverage.
- First real-data replay (default v0 config, zero costs): 1,565 trades over
  12 hours, win rate 0.643, expectancy -0.026 points/trade, profit factor
  0.954, bootstrap 95% CI [-0.101, +0.053]. No edge is demonstrated; results
  are descriptive and exclude real spread/slippage/commission.
- `active_symbols` on the options endpoint returns an different schema
  (`underlying_symbol`, `underlying_symbol_name`, `pip_size`); the adapter
  accepts both schemas.

Example:

```powershell
meanbb deriv-symbols --search "Volatility 75"
meanbb fetch-deriv-ticks ticks.csv --symbol VERIFIED_API_CODE --count 5000
meanbb fetch-deriv-history range.csv --symbol VERIFIED_API_CODE --start-epoch-seconds START --end-epoch-seconds END
meanbb aggregate-ticks ticks.csv bars.csv --symbol VERIFIED_API_CODE
```

Set `DERIV_APP_ID` or pass `--app-id` to use an application ID. The CLI
defaults to the `1089` testing ID shown in Deriv's public WebSocket example.
No API token is accepted or sent by the fetch commands. Public
active-symbol data is not proof that the instrument is available to a
specific account. A successful response is not independently fetched or
verified as part of unit tests; tests use mocked WebSocket exchanges. No
trading method or MCP runtime is included.

### Endpoint override and authorized symbol lookup

`DERIV_WS_URL` may hold a full WebSocket URL that replaces the default
`wss://ws.derivws.com/websockets/v3?app_id=...` endpoint for all Deriv
commands. On 2026-12-01 the legacy endpoint returned HTTP 520 while the
public options endpoint
`wss://api.derivws.com/trading/v1/options/ws/public` served the same JSON
message format for `active_symbols` and `ticks_history`. That endpoint uses
a different `active_symbols` schema (`underlying_symbol`,
`underlying_symbol_name`, `pip_size`); the parser accepts both schemas.

`deriv-symbols --token TOKEN` authorizes on the same connection and then
requests `active_symbols`, returning the account `loginid`, `is_virtual`,
`currency`, and `balance` alongside `account_specific: true`. The flag is
explicit-only (no environment default) so public commands never send
credentials accidentally. `pat_`-prefixed personal access tokens are rejected:
they belong to the newer `api.derivws.com` API, which authenticates
WebSocket sessions through an OTP endpoint
(`POST /trading/v1/options/accounts/{accountId}/otp`) rather than `authorize`;
that flow is not yet implemented.
