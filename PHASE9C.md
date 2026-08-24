# Phase 9C — Live Integration Wiring

Phase 9C connects the actual Phase 6 MEXC public data layer to:

```text
MEXC Public API
  ↓
closed-candle market data
  ↓
indicator calculations
  ↓
Phase 2 MTF
  ↓
Phase 4 TradePlanEngine
  ↓
Phase 3 ScoringEngine
  ↓
Phase 7 SignalPipeline / persistent dedup
  ↓
Phase 8 Telegram
```

## Safety gates

A signal is sent only when all are true:

1. Scoring decision is `APPROVED`.
2. MTF is bullishly aligned.
3. The Phase 4 LONG trade plan is valid.
4. Entry/SL/TP values are valid.
5. Signal identity is accepted by the persistent registry.

The project remains SPOT BUY / LONG only. No order execution code is present.

## Persistent deduplication

GitHub Actions runs are separate processes, so an in-memory registry alone is
not sufficient. Phase 9C stores state in:

```text
state/signal_state.json
```

The production workflow commits that state after a successful/complete scan.
The workflow has `concurrency` protection to prevent overlapping scans.

## Required GitHub configuration

Repository **Secrets**:

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
```

Repository **Variable**:

```text
SYMBOLS=BTCUSDT,ETHUSDT
```

Do not put Telegram credentials in repository variables.

## Manual tests

### 1. Telegram transport test

Dispatch `Production Scan` with:

```text
mode = telegram-test
```

Expected result: a `SYSTEM TEST` Telegram message.

### 2. Production scan

After the Telegram test succeeds, dispatch with:

```text
mode = production
```

The job will fetch closed candles from MEXC, calculate the analysis, and send
only approved signals.

### 3. cron-job.org

After the manual production run is verified, configure cron-job.org to call
GitHub `workflow_dispatch` for `production-scan.yml`.

Recommended schedule:

```text
*/30 * * * *
```

## Important limitation

The automated test suite uses mocked market data and does not certify the live
MEXC or Telegram services. The first real production run is therefore a smoke
test and must be monitored.
