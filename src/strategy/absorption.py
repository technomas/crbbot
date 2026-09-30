"""Selling Absorption Detector.
Identifies institutional absorption where selling volume surges but downward price progress stalls.
Evaluates:
- Volume Surge vs Baseline
- Price Progress constraint
- Lower Wick Rejection (bids absorbing market sells)
"""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import AbsorptionMetrics
from src.indicators.volume import analyze_volume


def detect_selling_absorption(
    df: pd.DataFrame,
    window: Optional[int] = None,
    volume_surge_ratio: Optional[float] = None,
    max_price_drop_pct: Optional[float] = None,
    wick_rejection_min_pct: Optional[float] = None,
    eval_index: Optional[int] = None,
) -> AbsorptionMetrics:
    """Detects institutional absorption of selling pressure.

    Mathematical Definition:
    1. Volume Surge: Across recent `window` candles, volume exceeds baseline (surge >= 1.2x).
    2. Zero or Negligible Downward Progress: Despite elevated volume, price drop from the window high
       does not exceed `max_price_drop_pct` (e.g. <= 1.5%), indicating aggressive passive limit buy orders.
    3. Rejection / Lower Wick Support: High prevalence of lower wicks (buyers stepping in during dips).
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    cfg_abs = config.strategy.absorption
    win = window or cfg_abs.window
    min_surge = volume_surge_ratio or cfg_abs.volume_surge_ratio
    max_drop = max_price_drop_pct or cfg_abs.max_price_drop_pct
    min_wick = wick_rejection_min_pct or cfg_abs.wick_rejection_min_pct

    if idx < win:
        return AbsorptionMetrics(
            is_absorbed=False,
            score=0.0,
            details="Insufficient candles for absorption analysis",
        )

    sub_df = df.iloc[idx - win + 1 : idx + 1].copy()
    opens = sub_df["open"].to_numpy(dtype=float)
    highs = sub_df["high"].to_numpy(dtype=float)
    lows = sub_df["low"].to_numpy(dtype=float)
    closes = sub_df["close"].to_numpy(dtype=float)
    volumes = sub_df["volume"].to_numpy(dtype=float)

    # 1. Volume surge calculation against historical pre-window shifted baseline
    vol_analysis = analyze_volume(df, median_window=20, eval_index=idx)
    prior_start = max(0, idx - win - 30)
    prior_end = max(1, idx - win + 1)
    prior_baseline = float(np.median(df["volume"].iloc[prior_start:prior_end].to_numpy(dtype=float)))
    if prior_baseline <= 0 or np.isnan(prior_baseline):
        prior_baseline = max(vol_analysis.baseline_volume, 1e-8)

    mean_window_vol = float(np.mean(volumes))
    window_vol_surge = mean_window_vol / prior_baseline
    recent_vol_surge = max(vol_analysis.volume_ratio, window_vol_surge)

    # 2. Downward progress calculation
    window_high = float(np.max(highs))
    current_close = closes[-1]
    price_progress_pct = max(0.0, ((window_high - current_close) / window_high) * 100.0)

    # 3. Lower wick rejection ratio
    candle_ranges = np.maximum(highs - lows, 1e-8)
    lower_wicks = np.minimum(opens, closes) - lows
    wick_ratios = lower_wicks / candle_ranges
    avg_wick_ratio = float(np.mean(wick_ratios[-5:]))

    # Evidence evaluation
    has_vol_surge = recent_vol_surge >= min_surge
    has_tight_progress = price_progress_pct <= max_drop
    has_wick_support = avg_wick_ratio >= min_wick

    # Scoring (0 to 20 points)
    score = 0.0
    if has_vol_surge:
        score += 8.0
    if has_tight_progress:
        score += 7.0
    if has_wick_support:
        score += 5.0

    score = min(20.0, score)

    # State: SELLING_ABSORPTION confirmed when high volume fails to push price down and lower wicks appear
    is_absorbed = has_vol_surge and has_tight_progress and (score >= 15.0)

    details = (
        f"VolSurge: {recent_vol_surge:.2f}x (>= {min_surge:.2f}x) | "
        f"PriceDrop: {price_progress_pct:.2f}% (<= {max_drop:.2f}%) | "
        f"AvgLowerWick: {avg_wick_ratio * 100:.1f}% (>= {min_wick * 100:.1f}%)"
    )

    return AbsorptionMetrics(
        is_absorbed=is_absorbed,
        volume_surge_ratio=round(recent_vol_surge, 2),
        price_progress_pct=round(price_progress_pct, 2),
        wick_rejection_pct=round(avg_wick_ratio * 100, 2),
        score=score,
        details=details,
    )
