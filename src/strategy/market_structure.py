"""Market Structure State Machine: UNKNOWN, BULLISH, BEARISH, TRANSITION.
Links BOS and CHoCH strictly to confirmed swing points with anti-lookahead validation.
Identifies Early Structure Shift (Early CHoCH) for Pre-Breakout setups.
"""

from __future__ import annotations
from typing import Optional
import pandas as pd
from src.indicators.structure import find_pivots_strictly_causal
from src.models import MarketStructure, TrendDirection


def analyze_market_structure(
    df: pd.DataFrame,
    pivot_left: int = 5,
    pivot_right: int = 3,
    eval_index: Optional[int] = None,
    timeframe: str = "15m",
) -> MarketStructure:
    """Evaluates causal market structure up to eval_index using a formal State Machine.

    State Machine Rules:
    - BEARISH: Series of Lower Highs (LH) and Lower Lows (LL).
    - TRANSITION (CHoCH): In a BEARISH or NEUTRAL state, candle closes above confirmed Lower High.
    - BULLISH: Series of Higher Highs (HH) and Higher Lows (HL), or confirmed CHoCH followed by BOS.
    - BULLISH BOS: In a BULLISH state, candle closes above confirmed Swing High.
    - EARLY STRUCTURE SHIFT: Recent candle high/close reclaims or tests previous LH before full breakout.
    """
    n = len(df)
    current_idx = eval_index if eval_index is not None else n - 1

    pivot_highs, pivot_lows = find_pivots_strictly_causal(
        df=df,
        left=pivot_left,
        right=pivot_right,
        max_eval_index=current_idx,
    )

    if len(pivot_highs) < 2 or len(pivot_lows) < 2:
        # Fallback to general price progression when market is strongly monotonic
        c = df["close"].to_numpy(dtype=float)
        fallback_trend = TrendDirection.NEUTRAL
        if len(c) >= 10:
            if c[current_idx] < c[0] and c[current_idx] < c[current_idx // 2]:
                fallback_trend = TrendDirection.BEARISH
            elif c[current_idx] > c[0] and c[current_idx] > c[current_idx // 2]:
                fallback_trend = TrendDirection.BULLISH

        return MarketStructure(
            timeframe=timeframe,
            trend=fallback_trend,
            structure_quality=0.0,
            early_structure_shift=False,
        )

    last_high_pivot = pivot_highs[-1]
    prev_high_pivot = pivot_highs[-2]
    last_low_pivot = pivot_lows[-1]
    prev_low_pivot = pivot_lows[-2]

    last_high = last_high_pivot.price
    prev_high = prev_high_pivot.price
    last_low = last_low_pivot.price
    prev_low = prev_low_pivot.price

    # Pivot geometric relations
    is_hh = last_high > prev_high
    is_hl = last_low > prev_low
    is_lh = last_high < prev_high
    is_ll = last_low < prev_low

    closes = df["close"].to_numpy(dtype=float)

    # Base trend state machine
    if is_hh and is_hl:
        base_trend = TrendDirection.BULLISH
    elif is_lh and is_ll:
        base_trend = TrendDirection.BEARISH
    elif is_hl and not is_ll:
        base_trend = TrendDirection.TRANSITION
    else:
        base_trend = TrendDirection.NEUTRAL

    has_bullish_bos = False
    has_bullish_choch = False
    bos_index = None
    choch_index = None
    early_shift = False

    # Check closes strictly between the confirmation time of last swing high and current_idx
    conf_idx = last_high_pivot.confirmed_at_index

    if conf_idx <= current_idx:
        for bar_idx in range(conf_idx, current_idx + 1):
            if closes[bar_idx] > last_high:
                if base_trend == TrendDirection.BULLISH:
                    has_bullish_bos = True
                    bos_index = bar_idx
                    break
                elif base_trend in (TrendDirection.BEARISH, TrendDirection.TRANSITION, TrendDirection.NEUTRAL):
                    has_bullish_choch = True
                    choch_index = bar_idx
                    base_trend = TrendDirection.TRANSITION
                    break

    # Early Structure Shift check: Recent close is testing or near last confirmed swing high (> 98.5%)
    # or higher low is confirmed
    if not has_bullish_bos and not has_bullish_choch:
        curr_c = closes[current_idx]
        if curr_c >= (last_high * 0.985) or is_hl:
            early_shift = True

    # If CHoCH occurred and price closed above an earlier high, upgrade to BULLISH
    if has_bullish_choch and is_hl:
        final_trend = TrendDirection.BULLISH
    else:
        final_trend = base_trend

    # Score breakdown (0 to 15)
    score = 0.0
    if final_trend == TrendDirection.BULLISH:
        score += 8.0
    elif final_trend == TrendDirection.TRANSITION:
        score += 5.0
    elif is_hl:
        score += 3.0

    if has_bullish_bos:
        score += 7.0
    elif has_bullish_choch:
        score += 5.0
    elif early_shift:
        score += 3.0

    score = min(15.0, score)

    return MarketStructure(
        timeframe=timeframe,
        trend=final_trend,
        last_swing_high=round(last_high, 8),
        last_swing_low=round(last_low, 8),
        last_bos_index=bos_index,
        last_choch_index=choch_index,
        has_bullish_bos=has_bullish_bos,
        has_bullish_choch=has_bullish_choch,
        early_structure_shift=early_shift or has_bullish_choch,
        structure_quality=score,
    )
