# Phase 5 — Backtesting & Statistical Validation

## Purpose

Phase 5 does not change the strategy to fit historical data. It creates a
reproducible test environment to determine whether the existing strategy has
an edge.

## Execution rules

1. Signals are evaluated only after the candle closes.
2. The signal callback receives `candles[:i+1]`.
3. No future candle is exposed to the strategy.
4. Entry includes configurable slippage.
5. Exit includes configurable slippage.
6. Fees are charged on both sides.
7. If SL and TP are both touched in the same candle, SL wins by default because
   OHLC data cannot reveal the intrabar sequence.
8. Open positions are marked at the final close.
9. Time-series data is never shuffled.

## Metrics

- Total return
- Maximum drawdown
- Win rate
- Profit factor
- Expectancy
- Average win/loss
- Consecutive losses
- Score bucket performance

## Walk-forward

Use chronological train/test windows. Parameters must be selected using the
training segment only, then evaluated once on the subsequent test segment.

## Minimum production gates

These are validation gates, not guaranteed targets:

- Profit Factor > 1.20
- Expectancy > 0 after fees/slippage
- Maximum drawdown acceptable for the account
- No single score bucket responsible for nearly all profits
- Positive out-of-sample expectancy
- Stable results across market regimes
- Sufficient sample size before deployment

A strategy that passes in-sample but fails walk-forward is considered invalid.
