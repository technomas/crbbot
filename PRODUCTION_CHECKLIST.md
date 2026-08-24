# Phase 9 — Production Release Checklist

## Automated verification
- [x] Python compilation
- [x] Full unittest suite
- [x] Syntax/AST audit
- [x] Conservative hard-coded-secret scan
- [x] Large-file audit
- [x] Git ignore rules
- [x] Environment template

## Architecture
- [x] Exchange/data layer isolated from analysis
- [x] Signal generation isolated from Telegram transport
- [x] Signal deduplication before delivery
- [x] Per-symbol cooldown
- [x] Retry/backoff
- [x] Circuit breaker
- [x] Health state
- [x] Structured logging

## Security
- [x] Telegram credentials read from environment
- [x] `.env` excluded from Git
- [ ] Configure GitHub repository Secrets
- [ ] Rotate any credential that was ever committed publicly
- [ ] Restrict GitHub Actions permissions to the minimum required

## Deployment
- [ ] Configure TELEGRAM_BOT_TOKEN as GitHub Secret
- [ ] Configure TELEGRAM_CHAT_ID as GitHub Secret
- [ ] Configure symbol universe explicitly
- [ ] Run one manual dry/test delivery
- [ ] Confirm the bot has permission to post to the target channel
- [ ] Confirm MEXC public market endpoints are reachable
- [ ] Enable the desired GitHub Actions schedule
- [ ] Monitor the first production runs

## Trading safety
- [ ] Verify signals are SPOT BUY only
- [ ] Verify no order-placement code exists in production path
- [ ] Verify closed candles only
- [ ] Verify minimum-history requirement
- [ ] Verify SL/TP and R:R constraints
- [ ] Verify duplicate/cooldown behavior

## Release status

Automated checks passed in the build environment. Live MEXC and live Telegram
were NOT contacted by the automated audit. Therefore this release is a
Production Candidate, not a claim of live-market certification.

## Phase 9C live integration
- [x] MEXC public client wired to production analyzer
- [x] Closed candles enforced
- [x] MTF wired to production analyzer
- [x] Risk engine wired to production analyzer
- [x] Scoring engine wired to production analyzer
- [x] Persistent cross-run signal deduplication
- [x] Telegram delivery wired
- [x] Production runtime wired through main.py
- [x] 42 automated tests passing
- [ ] Add TELEGRAM_BOT_TOKEN GitHub Secret
- [ ] Add TELEGRAM_CHAT_ID GitHub Secret
- [ ] Add SYMBOLS repository Variable
- [ ] Run telegram-test workflow
- [ ] Run one real production scan manually
- [ ] Configure cron-job.org after manual production verification


## Phase 9D final hardening
- [x] main.py wired to ProductionRuntime
- [x] Pending vs sent signal state
- [x] Failed Telegram delivery remains retryable
- [x] MEXC bounded retry/backoff
- [x] Conservative 20-symbol default
- [x] Live Telegram smoke-test workflow
- [x] Production configuration verification
- [x] Run ID logging
- [ ] Run Live Smoke Test on the real GitHub repository
- [ ] Run one manual Production Scan
- [ ] Configure cron-job.org only after the manual scan succeeds
