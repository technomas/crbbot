# Phase 4 — Entry, Stop Loss, Take Profit & Risk Engine

## Architecture

```text
Phase 3 Score
      |
      v
Signal Assembly
      |
      +---- rejected -> no trade
      |
      v
Trade Plan Engine
      |
      +---- structural SL (preferred)
      +---- ATR SL (fallback)
      +---- TP1 / TP2 / TP3
      +---- R:R validation
      +---- volatility / stop-distance validation
      |
      v
Final Signal
```

## Stop-loss rules

For LONG:
1. Prefer the latest confirmed 4H swing low.
2. Put the stop below that structure with an ATR buffer.
3. If structure is unavailable/invalid, use ATR fallback.
4. Reject if stop distance exceeds the configured maximum.

## Take-profit rules

- TP1 must satisfy minimum R:R (default 1.50R).
- Preferred TP1 = 2R.
- TP2 = 2.5R.
- TP3 = 3.5R.
- Structural resistance can be used to improve target placement.
- Targets are always monotonic.

## Position sizing

`calculate_position_size()` calculates quantity from:
- account equity
- risk %
- entry
- stop

It does not place orders.

## Production warning

Fees, slippage, latency, partial fills and spread must be included in Phase 5 backtesting. The risk engine deliberately does not pretend that theoretical prices equal execution prices.
