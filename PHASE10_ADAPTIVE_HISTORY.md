# Phase 10 — Adaptive Historical Analysis

This patch keeps newly listed MEXC USDT spot pairs eligible for discovery instead of rejecting them solely because 1D/1W history is short.

## Mandatory history
- 15m: 100 closed candles
- 1h: 100 closed candles
- 4h: 50 closed candles

## Optional history
- 1d: usable when at least 30 closed candles exist
- 1w: usable when at least 30 closed candles exist

Missing optional timeframes are omitted from MTF analysis. They are never fabricated, duplicated, or treated as bearish.

## Adaptive MTF
Full-history behavior retains the original 8-weight bullish/bearish alignment threshold. Partial profiles use an adaptive threshold based on available timeframe weights, with a minimum directional weight of 4 and a 60% available-weight requirement.

## New-listing labeling
Production signals expose `history_profile.mode=ADAPTIVE_NEW_LISTING` and include a warning identifying unavailable higher timeframes.

## Safety
The 15m/1h/4h minimums remain mandatory so a listing with only a few hours of data cannot produce a production BUY signal.
