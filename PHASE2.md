# Phase 2 — Unified MTF & Market Structure

## What changed

- Confirmed pivots now require left/right confirmation bars.
- The last `right` candles cannot create a new confirmed swing.
- BOS requires a CLOSED candle close beyond a confirmed swing.
- Liquidity sweep requires wick-through + close-back-through.
- MTF is centralized in `strategy/mtf.py`.
- Higher timeframes have greater weight: 1W/1D/4H > 1H > 15M.
- `strategy/mtf_gate.py` converts MTF analysis into an explicit approval/penalty.
- Added automated tests.

## Important integration rule

The pipeline should pass already-closed OHLCV arrays to:

```python
from strategy.mtf import analyze_multi_timeframe

mtf_result = analyze_multi_timeframe(candles_by_tf)
```

Then pass `mtf_result` into the scoring layer. Do **not** recalculate MTF inside scoring.

## Expected input

```python
candles_by_tf = {
    "1W": {"highs": [...], "lows": [...], "closes": [...], "volumes": [...]},
    "1D": {"highs": [...], "lows": [...], "closes": [...], "volumes": [...]},
    "4H": {"highs": [...], "lows": [...], "closes": [...], "volumes": [...]},
    "1H": {"highs": [...], "lows": [...], "closes": [...], "volumes": [...]},
    "15M": {"highs": [...], "lows": [...], "closes": [...], "volumes": [...]},
}
```

All candles must be closed before entering this layer.
