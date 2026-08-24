# Phases 7–9 release notes

## Phase 7: reliability

- `reliability.py` provides exponential-backoff retry, circuit breaking, and
  bounded signal deduplication with atomic JSON persistence.
- `run_bot.run_once` isolates a failed symbol and marks a signal only after
  Telegram confirms delivery.
- `health.py` exposes readiness checks; `scheduler.py` is available for local
  operation. GitHub Actions is the production scheduler entrypoint.

## Phase 8: Telegram

- `telegram_bot.py` formats entry, stop, three targets, score, confidence, and
  rationale.
- Delivery uses Telegram's HTTPS API and never requests exchange credentials.
- Messages explicitly state spot-only, manual recommendations.

## Phase 9: deployment and audit

The workflow runs the full unittest suite before a scan. Configure repository
secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, plus optional variables:

* `SYMBOLS` — comma-separated MEXC USDT symbols
* `SIGNAL_COOLDOWN_SECONDS` — default 3600
* `SIGNAL_STATE_PATH` — default `.signal-state.json`
* `LOG_LEVEL` — default INFO

cron-job.org should call the repository's GitHub Actions dispatch endpoint
using a GitHub token stored in cron-job.org, not in source control. The
workflow itself runs hourly as a fallback.

### Known operational boundary

GitHub-hosted runners are ephemeral. The JSON deduplication file protects
retries within a runner and can be persisted only if the deployment adds an
external state store or artifact strategy. For strict cross-run deduplication,
use a small persistent database/service before broadcasting at scale.

No live API key, exchange order endpoint, futures endpoint, leverage, short
logic, or claim of profitability is present in this release.