# Phase 3 — Scoring Engine v3

## Main changes

- Replaced additive 22-factor scoring with capped evidence categories.
- Maximum final score is exactly 100.
- Missing data earns **zero**, never a positive fallback score.
- MTF is consumed from `market_data.extra["mtf_result"]`; scoring does not recalculate MTF.
- Added independent `confidence` and `data_quality`.
- Added signal grades: `A+`, `A`, `B`, `C`, `REJECT`.
- Added explicit decision states: `APPROVED`, `WATCH`, `REJECTED`.
- Added score calibration utilities for future historical validation.

## Category caps

| Category | Max |
|---|---:|
| Market Regime | 12 |
| Trend / MTF | 20 |
| Structure | 18 |
| Momentum | 12 |
| Volume | 10 |
| Derivatives | 8 |
| Risk | 12 |
| Coin Quality | 8 |
| **Total** | **100** |

## Important

The score is **not a probability**. `confidence` is intentionally separate.

Before production, Phase 5 must validate:
- score bucket vs win rate
- expectancy
- profit factor
- drawdown
- regime-specific performance
- out-of-sample / walk-forward performance
