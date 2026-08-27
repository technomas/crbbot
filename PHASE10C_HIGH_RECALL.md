# Phase 10C — High-Recall Opportunity Scanner

## Objective
Increase recall for early breakout/accumulation setups without weakening the final MTF, scoring, or risk gates.

## Discovery changes
- `$1M` 24h quote-volume remains the standard-liquidity floor.
- `$250K` 24h quote-volume is the lower discovery floor; below-standard
  markets must show a strong leading setup to reach deep analysis.
- Dynamic universe remains the top 200 liquid USDT spot markets.
- Fast candidates increased from 30 to 45.
- Fast discovery floor reduced to 8; this is only a resource-allocation filter, not a BUY threshold.
- Added `volume_trend_ratio` to detect gradual accumulation, not only the latest candle spike.
- Added `accumulation_score` as a diagnostic leading-indicator score.
- Breakout proximity now rewards prices within 8% of the recent 15m high, with stronger rewards closer to resistance.
- Wide spread is still treated as execution friction/penalty rather than an automatic rejection.
- >25% 24h moves are penalized only when both current and trending volume are weak.
- A 24-candle fast window is sufficient for discovery; the scanner no longer
  rejects the minimum configured window by an off-by-one check.

## Two-tier approval
### Tier 1 — STANDARD
Uses the existing final requirements:
- Scoring approval threshold: 80
- Confidence: 65%+
- Data quality: 80%+
- Bullish MTF alignment
- Valid risk/trade plan
- Position-size multiplier: 1.0

### Tier 2 — EARLY_SPECULATIVE
A candidate must first show strong leading discovery evidence and then pass the deep safety gates:
- Deep score: 70+
- Confidence: 55%+
- Data quality: 80%+
- Bullish MTF alignment
- Valid risk/trade plan
- Accumulation score: 45+
- Position-size multiplier: 0.5

Tier 2 does **not** bypass MTF or risk validation.

## Files modified
- `production/dynamic_scanner.py`
- `production/runtime.py`
- `runtime/config.py`
- `telegram/formatter.py`
- `.env.example`
- `.github/workflows/production-scan.yml`
- `tests/test_dynamic_scanner.py`

## Validation
55 tests pass and Python compilation succeeds.
