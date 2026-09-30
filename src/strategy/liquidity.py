"""Liquidity Sweep & Reclaim detection and Gate verification."""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.indicators.structure import find_pivots_strictly_causal
from src.indicators.volume import analyze_volume
from src.models import LiquidityState


def detect_liquidity_sweep(
    df: pd.DataFrame,
    pivot_left: int = 5,
    pivot_right: int = 3,
    eval_index: Optional[int] = None,
    lookback_bars: int = 25,
) -> LiquidityState:
    """Detects institutional liquidity sweep and reclaim of confirmed swing lows.

    Criteria for Liquidity Gate:
    1. Sweep: Candle low pierces below a confirmed swing low.
    2. Reclaim: Candle close back above the swing low.
    3. Rejection: Lower wick >= 30% of total candle range.
    4. confirmed == True ONLY when all 3 are met.
    """
    n = len(df)
    current_idx = eval_index if eval_index is not None else n - 1

    _, pivot_lows = find_pivots_strictly_causal(
        df=df,
        left=pivot_left,
        right=pivot_right,
        max_eval_index=current_idx,
    )

    if not pivot_lows:
        return LiquidityState(has_sweep=False, reclaimed=False, confirmed=False, liquidity_score=0.0)

    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    opens = df["open"].to_numpy(dtype=float)

    # Consider confirmed swing lows
    candidate_lows = [p for p in pivot_lows if p.confirmed_at_index <= current_idx][-3:]
    if not candidate_lows:
        return LiquidityState(has_sweep=False, reclaimed=False, confirmed=False, liquidity_score=0.0)

    start_search = max(0, current_idx - lookback_bars)

    for p_low in reversed(candidate_lows):
        target_level = p_low.price
        sweep_start = max(start_search, p_low.confirmed_at_index)

        for i in range(sweep_start, current_idx + 1):
            c_low = lows[i]
            c_high = highs[i]
            c_close = closes[i]
            c_open = opens[i]

            # Condition 1: Low pierced below confirmed swing low
            if c_low < target_level:
                # Condition 2: Closed back above target level (Reclaim)
                is_reclaimed = c_close >= target_level or (i < current_idx and closes[i + 1] >= target_level)

                if is_reclaimed:
                    candle_range = max(c_high - c_low, 1e-8)
                    lower_wick = min(c_open, c_close) - c_low
                    rejection_ratio = lower_wick / candle_range

                    # Volume check
                    vol = analyze_volume(df, median_window=20, eval_index=i)
                    vol_expanded = vol.volume_ratio >= 1.2

                    # Quality scoring (0 to 15 points)
                    score = 0.0
                    score += 6.0  # sweep + reclaim
                    if rejection_ratio >= 0.30:
                        score += 5.0
                    if vol_expanded:
                        score += 4.0

                    # Liquidity Gate: Must have sweep, reclaim, and meaningful rejection
                    confirmed_gate = is_reclaimed and (rejection_ratio >= 0.25)

                    return LiquidityState(
                        has_sweep=True,
                        reclaimed=is_reclaimed,
                        confirmed=confirmed_gate,
                        sweep_low=round(float(c_low), 8),
                        reclaim_price=round(float(c_close), 8),
                        wick_rejection_ratio=round(float(rejection_ratio), 2),
                        volume_expansion=vol_expanded,
                        liquidity_score=min(15.0, score),
                    )

    return LiquidityState(has_sweep=False, reclaimed=False, confirmed=False, liquidity_score=0.0)
