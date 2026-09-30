"""Bearish Invalidation level calculation and status monitoring strictly based on market structure."""

from __future__ import annotations
from typing import Tuple, Optional
import pandas as pd
from src.models import OrderBlock, MarketStructure
from src.indicators.atr import calculate_atr


def calculate_bearish_invalidation_level(
    df: pd.DataFrame,
    order_block: Optional[OrderBlock],
    structure: Optional[MarketStructure],
    buffer_atr_mult: float = 0.15,
    eval_index: Optional[int] = None,
) -> float:
    """Calculates structural bearish invalidation level.

    Formula:
    invalidation_level = min(OB Low, Recent Confirmed Swing Low) - (buffer_atr_mult * ATR)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    atr_series = calculate_atr(df, period=14)
    atr_val = float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else (df["close"].iloc[idx] * 0.01)

    ref_low = df["close"].iloc[idx]

    if order_block is not None:
        ref_low = min(ref_low, order_block.ob_low)

    if structure is not None and structure.last_swing_low is not None:
        ref_low = min(ref_low, structure.last_swing_low)

    buffer = atr_val * buffer_atr_mult
    return round(float(ref_low - buffer), 8)


def evaluate_invalidation_proximity(
    current_price: float,
    invalidation_level: float,
    confirmation_level: float,
) -> Tuple[bool, float, str]:
    """Evaluates position of current closed candle relative to invalidation level.

    Returns:
        (is_invalidated, distance_pct, proximity_description)
    """
    # Strict rule: Invalidation occurs when closed price is at or below invalidation level
    if current_price <= invalidation_level:
        dist_pct = round(((invalidation_level - current_price) / current_price) * 100, 2)
        return True, dist_pct, "❌ تم كسر منطقة الانعكاس الهبوطي (Invalidated) - الصفقة ملغاة تماماً"

    distance_pct = round(((current_price - invalidation_level) / current_price) * 100, 2)

    if distance_pct <= 0.8:
        proximity_desc = f"⚠️ السعر قريب جداً من الانعكاس (+{distance_pct:.2f}%) - منطقة حذرة"
    elif current_price >= confirmation_level:
        proximity_desc = f"🚀 السعر أعلى من الانعكاس (+{distance_pct:.2f}%) - منطقة صاعدة مؤكدة"
    else:
        proximity_desc = f"السعر أعلى من الانعكاس (+{distance_pct:.2f}%) - منطقة صاعدة آمنة"

    return False, distance_pct, proximity_desc
