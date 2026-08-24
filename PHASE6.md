# Phase 6 — Production Market Data Layer

## Objectives

Phase 6 establishes a single canonical data boundary between MEXC and the
strategy engine.

```text
MEXC REST
   ↓
Exchange Adapter
   ↓
Normalization
   ↓
Validation
   ↓
Closed-Candle Guard
   ↓
TTL Cache
   ↓
MarketDataFeed
   ↓
Indicators / MTF / Scoring / Risk
```

## Safety rules

- The currently forming candle is never passed to strategy code.
- Malformed OHLCV is rejected.
- Duplicate timestamps are deduplicated.
- Candles are sorted chronologically.
- Missing/gapped series are not fabricated.
- Insufficient history is rejected by `MarketDataFeed`.
- HTTP 429/418 becomes `RateLimitError`.
- Network failures become `ExchangeError`.
- Public market data requires no API key.

## Important implementation note

The exact MEXC REST endpoint/interval naming should be verified against the
exchange API documentation before deployment. The adapter isolates this
dependency so the rest of the bot does not need to change if an endpoint or
interval mapping changes.

## Phase 6 does NOT

- execute orders
- store private API keys
- promise real-time websocket guarantees
- silently fill missing candles
- use the current open candle
