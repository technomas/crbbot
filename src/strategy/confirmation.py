"""Bullish confirmation level calculation and breakout verification.
Separates Mandatory Gates from discretionary Quality Scoring.
"""

from __future__ import annotations
from typing import Tuple, Optional
import pandas as pd
from src.models import OrderBlock, MarketStructure
from src.indicators.atr import calculate_atr
from src.indicators.volume import analyze_volume


def calculate_bullish_confirmation_level(
    df: pd.DataFrame,
    order_block: Optional[OrderBlock],
    structure: Optional[MarketStructure],
    buffer_atr_mult: float = 0.1,
    eval_index: Optional[int] = None,
) -> float:
    """Calculates dynamic bullish confirmation breakout level.

    Confirmation = max(OB High, Recent Confirmed Swing High) + (buffer_atr_mult * ATR)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    atr_series = calculate_atr(df, period=14)
    atr_val = float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else (df["close"].iloc[idx] * 0.01)

    ref_high = df["close"].iloc[idx]

    if order_block is not None:
        ref_high = max(ref_high, order_block.ob_high)

    if structure is not None and structure.last_swing_high is not None:
        ref_high = max(ref_high, structure.last_swing_high)

    buffer = atr_val * buffer_atr_mult
    return round(float(ref_high + buffer), 8)


def check_bullish_confirmation(
    df: pd.DataFrame,
    confirmation_level: float,
    min_volume_ratio: float = 1.3,
    eval_index: Optional[int] = None,
) -> Tuple[bool, float, float]:
    """Verifies if closed candle confirmed breakout above confirmation_level.

    Returns:
        (is_confirmed, current_close, volume_ratio)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    c_close = float(df["close"].iloc[idx])
    vol = analyze_volume(df, median_window=20, eval_index=idx)

    # Breakout requires closed price >= confirmation_level AND volume support
    is_confirmed = (c_close >= confirmation_level) and (vol.volume_ratio >= min_volume_ratio)

    return is_confirmed, c_close, vol.volume_ratio
