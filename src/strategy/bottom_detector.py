"""
Bottom Detection & Volatility Profiler.
Evaluates accumulation consolidation, higher-low stabilization, and volatility compression.
Calculates exact 24h market range and ATR volatility metrics.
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
    cycle_high_price: float
    range_24h_pct: float
    current_atr: float
    rejection_reason: Optional[str] = None


class BottomDetector:
    """Detects institutional accumulation bases, compression, and stabilization."""

    def __init__(
        self,
        min_drop_pct: float = 8.0,
        max_base_expansion_pct: float = 16.0,
        max_drift_from_base_pct: float = 16.0,
        compression_threshold: float = 0.85,
        **kwargs
    ):
        self.min_drop_pct = min_drop_pct
        self.max_base_expansion_pct = max_base_expansion_pct or max_drift_from_base_pct
        self.max_drift_from_base_pct = self.max_base_expansion_pct
        self.compression_threshold = compression_threshold

    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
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
        if len(df_15m) < 35:
            return BottomDetectionResult(
                is_bottom_valid=False,
                drop_from_high_pct=0.0,
                is_volatility_squeezed=False,
                volatility_type=VolatilityType.LOW,
                avg_movement_15m_pct=0.0,
                base_low_price=current_price,
                cycle_high_price=current_price,
                range_24h_pct=0.0,
                current_atr=0.0,
                rejection_reason="Need at least 35 bars"
            )

        cycle_high = float(df_15m["high"].max())
        cycle_low = float(df_15m["low"].min())
        drop_from_high_pct = ((cycle_high - current_price) / cycle_high) * 100.0 if cycle_high > 0 else 0.0
        range_24h_pct = ((cycle_high - cycle_low) / cycle_low) * 100.0 if cycle_low > 0 else 0.0

        atr_10 = self.calculate_atr(df_15m, period=10)
        atr_30 = self.calculate_atr(df_15m, period=30)
        atr_14 = self.calculate_atr(df_15m, period=14)

        current_atr = float(atr_14.iloc[-1]) if not np.isnan(atr_14.iloc[-1]) else (current_price * 0.005)
        avg_movement_pct = (current_atr / current_price) * 100.0 if current_price > 0 else 0.0

        if avg_movement_pct >= 0.70:
            vol_type = VolatilityType.HIGH
        elif avg_movement_pct >= 0.40:
            vol_type = VolatilityType.MEDIUM
        else:
            vol_type = VolatilityType.LOW

        val_atr30 = atr_30.iloc[-1]
        val_atr10 = atr_10.iloc[-1]
        is_squeezed = bool(val_atr10 <= (val_atr30 * 1.10)) if (not np.isnan(val_atr30) and val_atr30 > 0) else True

        drift_from_base_pct = ((current_price - cycle_low) / cycle_low) * 100.0 if cycle_low > 0 else 0.0

        if drift_from_base_pct > self.max_base_expansion_pct:
            is_valid = False
            reason = f"Overextended (+{drift_from_base_pct:.1f}% > {self.max_base_expansion_pct}%) from base low"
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
            cycle_high_price=round(cycle_high, 6),
            range_24h_pct=round(range_24h_pct, 2),
            current_atr=round(current_atr, 6),
            rejection_reason=reason
        )
