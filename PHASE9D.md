# Phase 9D — Final Production Hardening & Launch

## What was fixed

### 1. Production entry point is now real
`main.py --mode production` constructs `ProductionRuntime` and executes:

MEXC → ProductionAnalyzer → MTF → Scoring → Risk → SignalPipeline → Telegram.

### 2. Telegram failure no longer consumes a signal
Signal state now has:

- `pending`: reserved but not delivered
- `seen`: successfully delivered

A Telegram failure leaves the signal pending, allowing the next cron run to retry
the same signal instead of losing it.

### 3. MEXC transient failures retry
Bounded exponential backoff is applied to network/server/rate-limit failures.

### 4. Scan size is conservative
Default maximum is 20 symbols per run. Increase only after measuring latency and
rate-limit behavior.

### 5. Live smoke workflow
`.github/workflows/live-smoke-test.yml` sends a labeled Telegram SYSTEM TEST.
It does not perform market analysis.

### 6. Production workflow
`.github/workflows/production-scan.yml` is manually dispatchable and is designed
to be triggered by cron-job.org through GitHub `workflow_dispatch`.

## Launch order

1. Push this ZIP contents to GitHub.
2. Add repository Secrets:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Add repository Variable:
   - `SYMBOLS` (start with `BTCUSDT,ETHUSDT`)
4. Run **Live Smoke Test** manually.
5. Confirm the SYSTEM TEST message arrives.
6. Run **Production Scan** manually.
7. Inspect GitHub Actions logs and Telegram.
8. Only after a successful manual production scan, configure cron-job.org.
9. Start with 30-minute scheduling.

## Important limitation

The bot generates signals only; it does not place exchange orders.

Live market access cannot be certified by an offline build. The first manual
Production Scan is the final environment-dependent validation.
