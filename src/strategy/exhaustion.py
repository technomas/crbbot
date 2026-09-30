"""Downtrend Exhaustion Detector.
Identifies when selling pressure and downward momentum are decaying.
Evaluates:
- ATR-adjusted decline magnitude
- Momentum deterioration ratio
- Candle range contraction
- Repeated support reactions
"""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import ExhaustionMetrics
from src.indicators.atr import calculate_atr


def detect_downtrend_exhaustion(
    df: pd.DataFrame,
    lookback_bars: Optional[int] = None,
    min_decline_atr_mult: Optional[float] = None,
    momentum_deterioration_threshold: Optional[float] = None,
    range_contraction_threshold: Optional[float] = None,
    eval_index: Optional[int] = None,
) -> ExhaustionMetrics:
    """Detects institutional exhaustion in prior downtrend.

    Mathematical Definition:
    1. Decline Magnitude: Price has declined by at least `min_decline_atr_mult` * ATR from lookback high.
    2. Momentum Deterioration: The downward velocity of the second half of the lookback is noticeably
       less aggressive than the first half (velocity_recent / velocity_earlier < threshold).
    3. Range Contraction: The average candle range of recent candles is contracting relative to the trend average.
    4. Support Reaction: Lows are finding repeated bid support within a tight cluster without expanding downward.
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    cfg_exhaustion = config.strategy.exhaustion
    lookback = lookback_bars or cfg_exhaustion.lookback_bars
    min_decline_atr = min_decline_atr_mult or cfg_exhaustion.min_decline_atr_mult
    mom_threshold = momentum_deterioration_threshold or cfg_exhaustion.momentum_deterioration_threshold
    range_threshold = range_contraction_threshold or cfg_exhaustion.range_contraction_threshold

    if idx < lookback or n < (lookback + 14):
        return ExhaustionMetrics(
            is_exhausted=False,
            score=0.0,
            details="Insufficient candles for exhaustion evaluation",
        )

    # Causal slice: [idx - lookback : idx + 1]
    window_df = df.iloc[idx - lookback : idx + 1].copy()
    highs = window_df["high"].to_numpy(dtype=float)
    lows = window_df["low"].to_numpy(dtype=float)
    closes = window_df["close"].to_numpy(dtype=float)

    atr_series = calculate_atr(df, period=14)
    current_atr = float(atr_series.iloc[idx]) if not np.isnan(atr_series.iloc[idx]) else (closes[-1] * 0.01)
    if current_atr <= 0:
        current_atr = max(closes[-1] * 0.01, 1e-8)

    # 1. Decline Magnitude
    peak_high = float(np.max(highs[:-5])) if len(highs) > 5 else float(np.max(highs))
    current_close = closes[-1]
    decline_abs = max(0.0, peak_high - current_close)
    decline_atr_mult = decline_abs / current_atr

    has_meaningful_decline = decline_atr_mult >= min_decline_atr

    # 2. Momentum Deterioration (Split into earlier half vs recent half)
    half = lookback // 2
    earlier_drop = max(0.0, highs[0] - closes[half])
    recent_drop = max(0.0, closes[half] - closes[-1])
    # Avoid zero division
    mom_ratio = recent_drop / max(earlier_drop, current_atr * 0.5)

    has_momentum_decay = mom_ratio <= mom_threshold

    # 3. Candle Range Contraction
    candle_ranges = highs - lows
    trend_avg_range = float(np.mean(candle_ranges[:half])) if half > 0 else 1.0
    recent_avg_range = float(np.mean(candle_ranges[half:])) if half > 0 else 1.0
    range_ratio = recent_avg_range / max(trend_avg_range, 1e-8)

    has_range_contraction = range_ratio <= range_threshold

    # 4. Support Reaction Count (Lows clustering within 0.8 * ATR of the lowest low)
    lowest_low = float(np.min(lows))
    support_zone_ceiling = lowest_low + (0.8 * current_atr)
    support_touches = int(np.sum(lows[-half:] <= support_zone_ceiling))

    # Scoring (0 to 20 points)
    score = 0.0
    if has_meaningful_decline:
        score += 6.0
    if has_momentum_decay:
        score += 6.0
    if has_range_contraction:
        score += 4.0
    if support_touches >= 2:
        score += 4.0

    score = min(20.0, score)

    # State verdict: Must have decline AND (momentum decay or range contraction)
    is_exhausted = has_meaningful_decline and (has_momentum_decay or has_range_contraction) and (score >= 12.0)

    details = (
        f"Decline: {decline_atr_mult:.1f}x ATR | MomRatio: {mom_ratio:.2f} | "
        f"RangeRatio: {range_ratio:.2f} | Touches: {support_touches}"
    )

    return ExhaustionMetrics(
        is_exhausted=is_exhausted,
        decline_magnitude_atr=round(decline_atr_mult, 2),
        momentum_deterioration_ratio=round(mom_ratio, 2),
        range_contraction_ratio=round(range_ratio, 2),
        support_reaction_count=support_touches,
        score=score,
        details=details,
    )
