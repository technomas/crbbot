
# Phase 8 — Telegram Bot & Signal Delivery

## Scope

Phase 8 adds the production delivery layer for Telegram.

### Components

```text
Phase 7 Approved Signal
        ↓
SignalDeliveryService
        ↓
TelegramDelivery
        ↓
TelegramClient
        ↓
Telegram Bot API
```

## Reliability

- Standard-library HTTP client
- retry on transient network/API errors
- exponential backoff
- permanent vs transient Telegram errors
- configurable timeout
- configurable attempt count
- no secrets in source code

## Message format

The signal includes:

- Symbol
- Score / 100
- Confidence
- Grade
- Market regime
- Direction
- Entry
- Stop Loss
- TP1 / TP2 / TP3
- R:R
- Key reasons
- Spot-only disclaimer

## Important architecture rule

Telegram is transport only.

It must NOT:
- calculate indicators
- calculate scores
- modify SL/TP
- create signals
- bypass Phase 7 deduplication

A failed Telegram request therefore cannot create a duplicate trading signal.

## Environment variables

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
TELEGRAM_TIMEOUT_SECONDS=10
TELEGRAM_ATTEMPTS=3
```

Never commit the token to GitHub.

## Before production

Set GitHub repository secrets instead of putting credentials in `.py` files.
Phase 9 will perform the final integration/security/deployment audit.
