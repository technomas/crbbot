# Phase 10 — Dynamic Scanner Blacklist Update

The dynamic scanner no longer relies on the old fixed `SYMBOLS` list for
production discovery.

The former fixed examples are now excluded through:

`MARKET_BLACKLIST=BTCUSDT,ETHUSDT`

The blacklist is applied before the liquidity universe is selected, so
blacklisted pairs cannot consume one of the top-200 slots.

## Runtime flow

MEXC Spot USDT universe
→ blacklist filter
→ volume >= $1M
→ top 200 by quote volume
→ fast screening
→ top 30
→ deep MTF/scoring/risk
→ top 5 approved signals
→ Telegram

To change the blacklist, edit the `MARKET_BLACKLIST` environment variable.
It is comma-separated.

Production dynamic mode no longer needs the `SYMBOLS` repository variable.
