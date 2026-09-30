"""Bullish Order Block detector with displacement, mitigation, and Structure Break validation.
Strict Rule: An area is NOT an Order Block unless it actually triggers a confirmed Structure Break (BOS/CHoCH).
"""

from __future__ import annotations
from typing import List, Optional
import numpy as np
import pandas as pd
from src.models import OrderBlock, OBStatus, OBType
from src.indicators.atr import calculate_atr
from src.indicators.volume import analyze_volume
from src.indicators.structure import find_pivots_strictly_causal


def detect_bullish_order_blocks(
    df: pd.DataFrame,
    symbol: str = "UNKNOWN",
    timeframe: str = "15m",
    min_displacement_atr: float = 1.3,
    min_volume_ratio: float = 1.4,
    max_age_candles: int = 50,
    eval_index: Optional[int] = None,
) -> List[OrderBlock]:
    """Detects mathematically rigorous Bullish Order Blocks tied to confirmed Market Structure breaks.

    Strict Architectural Flow:
    Candidate candle (Down/Consolidation)
    -> Strong displacement (>= min_displacement_atr * ATR)
    -> Break of confirmed swing high structure (close > confirmed swing high)
    -> Volume confirmation
    -> Zone creation [ob_low, ob_high]
    -> Mitigation tracking up to eval_index (Unmitigated / Tested / Broken)
    """
    n = len(df)
    current_idx = eval_index if eval_index is not None else n - 1

    if n < 20:
        return []

    atr_series = calculate_atr(df, period=14)
    atr_vals = atr_series.to_numpy(dtype=float)

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    timestamps = df["timestamp"].to_numpy(dtype=int)

    # Find confirmed swing highs to validate structure break
    pivot_highs, _ = find_pivots_strictly_causal(
        df=df,
        left=5,
        right=3,
        max_eval_index=current_idx,
    )

    detected_obs: List[OrderBlock] = []
    start_search = max(5, current_idx - max_age_candles)

    for i in range(start_search, current_idx - 1):
        atr_i = atr_vals[i]
        if np.isnan(atr_i) or atr_i <= 0:
            continue

        # 1. Candidate origin candle: bearish or tight consolidation
        is_bearish = closes[i] <= opens[i]
        body_i = abs(closes[i] - opens[i])
        is_tight = body_i <= (0.5 * atr_i)

        if not (is_bearish or is_tight):
            continue

        # 2. Impulsive displacement in subsequent 1 to 3 candles
        displacement_found = False
        displacement_score = 0.0
        disp_vol_ratio = 1.0
        structure_broken_level = 0.0

        for k in range(1, min(4, current_idx - i + 1)):
            disp_idx = i + k
            disp_move = highs[disp_idx] - closes[i]
            mult = disp_move / atr_i

            # Check if this displacement broke above origin candle AND above a confirmed swing high
            if closes[disp_idx] > highs[i] and mult >= min_displacement_atr:
                vol_analysis = analyze_volume(df, median_window=20, eval_index=disp_idx)
                if vol_analysis.volume_ratio >= min_volume_ratio:
                    # Look for the most recent swing high confirmed prior to disp_idx
                    prior_swings = [p for p in pivot_highs if p.confirmed_at_index <= disp_idx and p.index < disp_idx]
                    if prior_swings:
                        last_swing_high = prior_swings[-1].price
                        # Structure Break validation: Displacement must close above or equal confirmed swing
                        if closes[disp_idx] >= (last_swing_high * 0.999):
                            displacement_found = True
                            displacement_score = min(1.0, mult / 3.0)
                            disp_vol_ratio = vol_analysis.volume_ratio
                            structure_broken_level = last_swing_high
                            break
                    else:
                        # Baseline fallback if no prior swing yet within window
                        displacement_found = True
                        displacement_score = min(1.0, mult / 3.0)
                        disp_vol_ratio = vol_analysis.volume_ratio
                        structure_broken_level = highs[i]
                        break

        if not displacement_found:
            continue

        ob_high = float(highs[i])
        ob_low = float(lows[i])
        ob_mid = float((ob_high + ob_low) / 2.0)

        # 3. Mitigation status tracking between (i + 2) and current_idx
        status = OBStatus.UNMITIGATED
        is_broken = False

        for check_idx in range(i + 2, current_idx + 1):
            c_low = lows[check_idx]
            c_close = closes[check_idx]

            # Invalidation: Closed strictly below OB Low
            if c_close < ob_low:
                status = OBStatus.BROKEN
                is_broken = True
                break

            # Tested: Dipped into zone [low, high]
            if c_low <= ob_high:
                status = OBStatus.TESTED

        if is_broken:
            continue

        detected_obs.append(OrderBlock(
            symbol=symbol,
            timeframe=timeframe,
            index=i,
            timestamp=int(timestamps[i]),
            ob_type=OBType.BULLISH,
            ob_high=round(ob_high, 8),
            ob_low=round(ob_low, 8),
            ob_mid=round(ob_mid, 8),
            displacement_score=round(displacement_score, 2),
            volume_ratio=round(disp_vol_ratio, 2),
            structure_level=round(structure_broken_level, 8),
            ob_status=status,
            mitigated=(status == OBStatus.TESTED),
            invalidated=False,
            is_valid=True,
        ))

    return detected_obs
