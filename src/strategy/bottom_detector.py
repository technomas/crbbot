"""
Bottom Detection & Volatility Profiler.
Evaluates downtrend capitulation, base stabilization, and ATR compression.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import numpy as np
import pandas as pd


class VolatilityType(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass
class BottomDetectionResult:
    is_bottom_valid: bool
    drop_from_high_pct: float
    is_volatility_squeezed: bool
    volatility_type: VolatilityType
    avg_movement_15m_pct: float
    base_low_price: float
    current_atr: float
    rejection_reason: Optional[str] = None


class BottomDetector:
    """Detects institutional accumulation bases and volatility compression."""

    def __init__(
        self,
        min_drop_pct: float = 20.0,
        compression_threshold: float = 0.75
    ):
        self.min_drop_pct = min_drop_pct
        self.compression_threshold = compression_threshold

    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Calculates Average True Range (ATR)."""
        high = df["high"]
        low = df["low"]
        close = df["close"].shift(1)

        tr1 = high - low
        tr2 = (high - close).abs()
        tr3 = (low - close).abs()

        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return tr.rolling(window=period).mean()

    def analyze_bottom(
        self,
        df_15m: pd.DataFrame,
        current_price: float
    ) -> BottomDetectionResult:
        """Evaluates whether current price is stabilizing in a valid accumulation bottom."""
        if len(df_15m) < 40:
            return BottomDetectionResult(
                is_bottom_valid=False,
                drop_from_high_pct=0.0,
                is_volatility_squeezed=False,
                volatility_type=VolatilityType.LOW,
                avg_movement_15m_pct=0.0,
                base_low_price=current_price,
                current_atr=0.0,
                rejection_reason="Insufficient candle history (need at least 40 bars)"
            )

        # 1. فحص الهبوط السابق (Capitulation Drop)
        cycle_high = float(df_15m["high"].max())
        cycle_low = float(df_15m["low"].min())
        drop_from_high_pct = ((cycle_high - current_price) / cycle_high) * 100.0

        # 2. حساب الـ ATR ومعدل الحركة اللحظي
        atr_10 = self.calculate_atr(df_15m, period=10)
        atr_30 = self.calculate_atr(df_15m, period=30)
        atr_14 = self.calculate_atr(df_15m, period=14)

        current_atr = float(atr_14.iloc[-1]) if not np.isnan(atr_14.iloc[-1]) else 0.001
        avg_movement_pct = (current_atr / current_price) * 100.0 if current_price > 0 else 0.0

        # 3. تصنيف التقلب
        if avg_movement_pct >= 0.70:
            vol_type = VolatilityType.HIGH
        elif avg_movement_pct >= 0.40:
            vol_type = VolatilityType.MEDIUM
        else:
            vol_type = VolatilityType.LOW

        # 4. انضغاط التقلب (Volatility Compression Squeeze)
        atr_ratio = float(atr_10.iloc[-1] / atr_30.iloc[-1]) if (not np.isnan(atr_30.iloc[-1]) and atr_30.iloc[-1] > 0) else 1.0
        is_squeezed = atr_ratio <= self.compression_threshold

        # 5. استقرار القاع (Range Stability): السعر لا يبتعد عن أدنى قاع بأكثر من 3 أضعاف الـ ATR
        distance_from_base = current_price - cycle_low
        is_near_base = distance_from_base <= (3.5 * current_atr)

        # التحقق من شروط القاع
        if drop_from_high_pct < self.min_drop_pct:
            is_valid = False
            reason = f"Drop from high ({drop_from_high_pct:.1f}%) is less than required {self.min_drop_pct}%"
        elif not is_near_base:
            is_valid = False
            reason = "Price has drifted too far above the base consolidation low"
        else:
            is_valid = True
            reason = None

        return BottomDetectionResult(
            is_bottom_valid=is_valid,
            drop_from_high_pct=round(drop_from_high_pct, 2),
            is_volatility_squeezed=is_squeezed,
            volatility_type=vol_type,
            avg_movement_15m_pct=round(avg_movement_pct, 2),
            base_low_price=round(cycle_low, 6),
            current_atr=round(current_atr, 6),
            rejection_reason=reason
        )