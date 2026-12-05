# Deriv MCP Assessment

**Assessed:** 2026-11-28  
**Decision:** Do not add a Deriv MCP dependency to the application at this time.

## Summary

No Deriv-maintained MCP server or Deriv MCP tool connection could be verified
in this assessment. The current coding session also has no Deriv-specific MCP
tools connected. Public search surfaced third-party projects, but their stated
capabilities do not satisfy the project's core requirement: reliable access to
historical V75 (1s) ticks for 1-second bar construction.

This is a bounded assessment of the references below, not proof that no private,
new, or unindexed Deriv MCP exists.

## Projects found

### `deriv-market-mcp`

Repository: [thegreatola/deriv-market-mcp](https://github.com/thegreatola/deriv-market-mcp)

Its README describes a third-party, read-only MCP using Deriv's public feed.
Listed tools include market listing, latest prices, trading hours, and OHLC
candles. The README states that candle intervals range from M1 to D1, with up
to 500 candles. That granularity cannot supply the raw 1-second tick history
needed for this project's bar construction and backtests. It may be useful for
manual market discovery, but its results must not be used as evidence for the
1-second strategy or as a source of account-specific symbol verification.

The README also states the project requires Node 22 or later. No package was
installed and no server was run as part of this assessment.

### `mcp-deriv-api-server`

Repository mirror: [mcp-research/raju-deriv__mcp-deriv-api-server](https://github.com/mcp-research/raju-deriv__mcp-deriv-api-server)

The mirrored README describes tools for `active_symbols` and account balance
and requires a `DERIV_API_TOKEN`. It does not document raw tick-history tools.
It is third-party software and a mirror, not verified as a Deriv-maintained
server. It must not be given account tokens until its source, transport,
credential handling, and actual tool behavior have been independently reviewed.

## Project fit and decision

The existing codebase deliberately separates external acquisition from local
research: normalized ticks are imported from CSV, and the backtest engine
operates on validated closed bars. Neither MCP project currently provides a
verified path for obtaining account-authoritative V75 (1s) historical ticks.
Therefore:

- Do not add either server as a runtime dependency or make it part of normal
  project execution.
- Keep the CSV workflow as the tested offline boundary.
- For eventual symbol verification and tick-history acquisition, implement
  against Deriv's documented WebSocket API (`active_symbols` and
  `ticks_history`) after validating the API schema and access requirements.
- An MCP can be reconsidered as an optional research/discovery adapter only if
  it is maintained, source-reviewed, provides the required raw tick data, and
  makes its provenance and rate-limit behavior explicit.
- Do not send API tokens, account data, or trading instructions to an
  unreviewed third-party MCP.

The direct Deriv API remains the data acquisition path. The codebase now has a
read-only public `active_symbols` and `ticks_history` adapter using a schema
revision pinned in [deriv-api.md](deriv-api.md). Public `active_symbols`
results are not account-specific; a third-party MCP response or public
response alone must not verify account availability of `1HZ75V`. Retain the
request and response metadata when target-account verification is eventually
performed.

## References

- [Deriv API developer documentation](https://developers.deriv.com/docs/)
- [Deriv API documentation repository](https://github.com/binary-com/deriv-api-docs)
- [Active symbols API terminology](https://github.com/binary-com/deriv-api-docs/blob/master/docs/_terminology/trading/active-symbols/index.md)
- [Ticks history API terminology](https://github.com/binary-com/deriv-api-docs/blob/master/docs/_terminology/trading/tick/ticks-history/index.md)
- [Third-party read-only market MCP](https://github.com/thegreatola/deriv-market-mcp)
- [Third-party token-based API MCP mirror](https://github.com/mcp-research/raju-deriv__mcp-deriv-api-server)
