"""
Pivot Range & Key Zones Engine.
Calculates Central Pivot Range (CPR) and evaluates price location relative to pivotal bands.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import pandas as pd


class PivotTrend(str, Enum):
    BULLISH_ABOVE = "BULLISH_ABOVE"
    INSIDE_RANGE = "INSIDE_RANGE"
    BEARISH_BELOW = "BEARISH_BELOW"


@dataclass
class PivotAnalysisResult:
    pivot_price: float         # النقطة المحورية المركزية (PP)
    pivot_high: float          # سقف المنطقة المحورية (TC)
    pivot_low: float           # قاع المنطقة المحورية (BC)
    current_price: float       # السعر الحالي
    distance_pct: float        # نسبة البعد عن المحور بالـ %
    trend: PivotTrend          # الاتجاه بالنسبة للمنطقة
    is_buy_eligible: bool      # هل مؤهل للشراء؟ (فوق المحور وغير متضخم)
    rejection_reason: Optional[str] = None


class PivotEngine:
    """Calculates Central Pivot Range (CPR) based on intermediate timeframe bars."""

    def __init__(self, max_allowed_distance_pct: float = 14.0):
        self.max_allowed_distance_pct = max_allowed_distance_pct

    def calculate_cpr(self, high: float, low: float, close: float) -> tuple[float, float, float]:
        """
        Calculates CPR levels:
        - Pivot Point (PP) = (High + Low + Close) / 3
        - Bottom Central (BC) = (High + Low) / 2
        - Top Central (TC) = (PP - BC) + PP
        """
        pp = (high + low + close) / 3.0
        bc = (high + low) / 2.0
        tc = (pp - bc) + pp

        upper_band = max(tc, bc)
        lower_band = min(tc, bc)
        return pp, upper_band, lower_band

    def evaluate_price_location(
        self,
        df_bars: pd.DataFrame,
        current_price: float
    ) -> PivotAnalysisResult:
        """
        Evaluates current price against CPR of the previous closed period.
        """
        if len(df_bars) < 2:
            return PivotAnalysisResult(
                pivot_price=current_price,
                pivot_high=current_price,
                pivot_low=current_price,
                current_price=current_price,
                distance_pct=0.0,
                trend=PivotTrend.INSIDE_RANGE,
                is_buy_eligible=False,
                rejection_reason="Insufficient candle history for CPR"
            )

        prev_bar = df_bars.iloc[-2]
        high = float(prev_bar["high"])
        low = float(prev_bar["low"])
        close = float(prev_bar["close"])

        pp, upper_band, lower_band = self.calculate_cpr(high, low, close)
        distance_pct = ((current_price - pp) / pp) * 100.0

        if current_price > upper_band:
            trend = PivotTrend.BULLISH_ABOVE
            if distance_pct > self.max_allowed_distance_pct:
                is_buy_eligible = False
                rejection_reason = f"Price overextended (+{distance_pct:.2f}% > {self.max_allowed_distance_pct}%)"
            else:
                is_buy_eligible = True
                rejection_reason = None
        elif current_price < lower_band:
            trend = PivotTrend.BEARISH_BELOW
            is_buy_eligible = False
            rejection_reason = "Price is below Pivot Support Zone"
        else:
            trend = PivotTrend.INSIDE_RANGE
            is_buy_eligible = False
            rejection_reason = "Price is trapped inside Pivot Band"

        return PivotAnalysisResult(
            pivot_price=round(pp, 6),
            pivot_high=round(upper_band, 6),
            pivot_low=round(lower_band, 6),
            current_price=round(current_price, 6),
            distance_pct=round(distance_pct, 2),
            trend=trend,
            is_buy_eligible=is_buy_eligible,
            rejection_reason=rejection_reason
        )