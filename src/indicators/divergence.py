"""RSI Bullish Divergence detection strictly using confirmed structural pivots.
Provides structured BullishDivergenceResult with valid gate flag and confirmation timestamp.
"""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.indicators.rsi import calculate_rsi
from src.indicators.structure import find_pivots_strictly_causal
from src.models import RSIDivergenceResult


def detect_bullish_rsi_divergence(
    df: pd.DataFrame,
    rsi_period: int = 14,
    rsi_oversold: float = 40.0,
    pivot_left: int = 5,
    pivot_right: int = 3,
    min_pivot_distance: int = 5,
    max_pivot_distance: int = 60,
    min_rsi_difference: float = 1.5,
    min_price_diff_pct: float = -0.001,
    eval_index: Optional[int] = None,
) -> RSIDivergenceResult:
    """Detects causal Bullish RSI Divergence with explicit valid mandatory gate flag."""
    n = len(df)
    current_bar = eval_index if eval_index is not None else n - 1

    if n < (rsi_period + pivot_left + pivot_right + 10):
        return RSIDivergenceResult(has_divergence=False, valid=False)

    rsi_series = calculate_rsi(df["close"], period=rsi_period)
    timestamps = df["timestamp"].to_numpy(dtype=int)

    _, pivot_lows = find_pivots_strictly_causal(
        df=df,
        left=pivot_left,
        right=pivot_right,
        max_eval_index=current_bar,
    )

    if len(pivot_lows) < 2:
        return RSIDivergenceResult(has_divergence=False, valid=False)

    p2 = pivot_lows[-1]
    if p2.confirmed_at_index > current_bar:
        return RSIDivergenceResult(has_divergence=False, valid=False)

    # Must be reasonably recent
    if (current_bar - p2.confirmed_at_index) > 25:
        return RSIDivergenceResult(has_divergence=False, valid=False)

    rsi_values = rsi_series.to_numpy(dtype=float)

    for p1 in reversed(pivot_lows[:-1]):
        dist = p2.index - p1.index
        if dist < min_pivot_distance:
            continue
        if dist > max_pivot_distance:
            break

        price1 = p1.price
        price2 = p2.price
        rsi1 = rsi_values[p1.index]
        rsi2 = rsi_values[p2.index]

        if np.isnan(rsi1) or np.isnan(rsi2):
            continue

        if rsi1 > (rsi_oversold + 10.0):
            continue

        price_ratio = (price2 - price1) / price1
        price_lower_low = price_ratio <= min_price_diff_pct
        rsi_diff = rsi2 - rsi1
        rsi_higher_low = rsi_diff >= min_rsi_difference

        if price_lower_low and rsi_higher_low:
            score = 15.0 if rsi_diff >= 4.0 else 10.0
            return RSIDivergenceResult(
                has_divergence=True,
                valid=True,
                price_pivot_1=round(price1, 8),
                price_pivot_2=round(price2, 8),
                rsi_pivot_1=round(float(rsi1), 2),
                rsi_pivot_2=round(float(rsi2), 2),
                price_change_pct=round(float(price_ratio * 100), 2),
                rsi_change=round(float(rsi_diff), 2),
                confirmed_at_index=p2.confirmed_at_index,
                confirmation_time=int(timestamps[p2.confirmed_at_index]),
                divergence_score=score,
            )

    return RSIDivergenceResult(has_divergence=False, valid=False)
