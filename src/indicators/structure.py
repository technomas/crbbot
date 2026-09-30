"""Swing point and pivot detection strictly devoid of look-ahead bias.
Ensures pivot_timestamp and confirmation_timestamp are explicitly decoupled.
"""

from __future__ import annotations
from typing import List, Tuple, Optional
import numpy as np
import pandas as pd
from src.models import Pivot


def find_pivots_strictly_causal(
    df: pd.DataFrame,
    left: int = 5,
    right: int = 3,
    max_eval_index: Optional[int] = None,
) -> Tuple[List[Pivot], List[Pivot]]:
    """Detects Pivot Highs and Pivot Lows ensuring NO look-ahead bias.

    A pivot at candle index `p` requires `left` bars before and `right` bars after.
    CRITICAL: This pivot is ONLY confirmed and visible to the strategy at bar `p + right`.
    The strategy CANNOT utilize this pivot before its confirmation_at_timestamp.
    """
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    timestamps = df["timestamp"].to_numpy(dtype=int)
    n = len(df)

    eval_limit = max_eval_index if max_eval_index is not None else n - 1

    pivot_highs: List[Pivot] = []
    pivot_lows: List[Pivot] = []

    for p in range(left, eval_limit - right + 1):
        # 1. Check Pivot High
        is_pivot_high = True
        p_high = highs[p]

        for l_idx in range(p - left, p):
            if highs[l_idx] > p_high:
                is_pivot_high = False
                break

        if is_pivot_high:
            for r_idx in range(p + 1, p + right + 1):
                if highs[r_idx] >= p_high:
                    is_pivot_high = False
                    break

        if is_pivot_high:
            confirmed_at = p + right
            if confirmed_at <= eval_limit:
                pivot_highs.append(Pivot(
                    index=p,
                    timestamp=int(timestamps[p]),
                    price=float(p_high),
                    pivot_type="HIGH",
                    confirmed_at_index=confirmed_at,
                    confirmed_at_timestamp=int(timestamps[confirmed_at]),
                ))

        # 2. Check Pivot Low
        is_pivot_low = True
        p_low = lows[p]

        for l_idx in range(p - left, p):
            if lows[l_idx] < p_low:
                is_pivot_low = False
                break

        if is_pivot_low:
            for r_idx in range(p + 1, p + right + 1):
                if lows[r_idx] <= p_low:
                    is_pivot_low = False
                    break

        if is_pivot_low:
            confirmed_at = p + right
            if confirmed_at <= eval_limit:
                pivot_lows.append(Pivot(
                    index=p,
                    timestamp=int(timestamps[p]),
                    price=float(p_low),
                    pivot_type="LOW",
                    confirmed_at_index=confirmed_at,
                    confirmed_at_timestamp=int(timestamps[confirmed_at]),
                ))

    return pivot_highs, pivot_lows
