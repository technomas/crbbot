"""
3-Engine Confluence & Scoring Matrix.
Integrates Order Book Liquidity, Retail Momentum, and Institutional Order Blocks.
Enforces the 2-out-of-3 engines qualification rule with scaled confidence scoring.
"""

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional
import numpy as np
import pandas as pd

from src.data.mexc_client import OrderBookWallResult
from src.strategy.pivot_engine import PivotAnalysisResult, PivotTrend


class ConfluenceStatus(str, Enum):
    APPROVED = "APPROVED"
    PRE_BREAKOUT_WATCH = "PRE_BREAKOUT_WATCH"
    REJECTED = "REJECTED"


@dataclass
class ConfluenceReport:
    symbol: str
    status: ConfluenceStatus
    active_engines_count: int           # عدد المحركات النشطة (2 أو 3)
    active_sources: str                 # نص المصادر بالعربية
    confidence_score: float             # نسبة الثقة (مثلاً 88.0% أو 99.0%)
    engine_1_liquidity_active: bool     # محرك جدران السيولة
    engine_2_momentum_active: bool      # محرك زخم المضاربين
    engine_3_institutional_active: bool # محرك كتل المؤسسات (اختياري)
    rejection_reason: Optional[str] = None


class ConfluenceEngine:
    """Evaluates the 3 quantitative engines and calculates the confluence score."""

    @staticmethod
    def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """Calculates Relative Strength Index (RSI)."""
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50.0)

    def evaluate(
        self,
        symbol: str,
        df_15m: pd.DataFrame,
        order_book_walls: OrderBookWallResult,
        pivot_result: PivotAnalysisResult
    ) -> ConfluenceReport:
        """Evaluates confluence across all 3 engines with the 2-of-3 rule."""

        # 🛑 البوابة الإلزامية الصلبة (Hard Gate):
        # إذا كان السعر أسفل منطقة الدعم المحورية (Bearish)، تُرفض الصفقة فوراً بغض النظر عن أي شيء
        if pivot_result.trend == PivotTrend.BEARISH_BELOW:
            return ConfluenceReport(
                symbol=symbol,
                status=ConfluenceStatus.REJECTED,
                active_engines_count=0,
                active_sources="لا يوجد",
                confidence_score=0.0,
                engine_1_liquidity_active=False,
                engine_2_momentum_active=False,
                engine_3_institutional_active=False,
                rejection_reason="Price is strictly below Pivot Support Zone"
            )

        if len(df_15m) < 25:
            return ConfluenceReport(
                symbol=symbol,
                status=ConfluenceStatus.REJECTED,
                active_engines_count=0,
                active_sources="بيانات غير كافية",
                confidence_score=0.0,
                engine_1_liquidity_active=False,
                engine_2_momentum_active=False,
                engine_3_institutional_active=False,
                rejection_reason="Need at least 25 bars for momentum analysis"
            )

        # ==========================================
        # 1. المحرك الأول: جدران السيولة في دفتر الأوامر
        # ==========================================
        e1_liquidity = bool(
            order_book_walls.has_dominant_wall
            and order_book_walls.buy_walls_count >= 1
            and order_book_walls.bid_to_ask_ratio >= 1.20
        )

        # ==========================================
        # 2. المحرك الثاني: زخم المضاربين وتسارع الفوليوم
        # ==========================================
        vol = df_15m["volume"]
        vol_sma20 = vol.rolling(window=20).mean().iloc[-1]
        current_vol = vol.iloc[-1]
        volume_accelerated = bool(current_vol >= (1.20 * vol_sma20)) if vol_sma20 > 0 else False

        rsi_series = self.calculate_rsi(df_15m["close"], period=14)
        current_rsi = float(rsi_series.iloc[-1])
        prev_rsi = float(rsi_series.iloc[-2])
        rsi_recovering = bool((38.0 <= current_rsi <= 68.0) and (current_rsi >= prev_rsi))

        e2_momentum = bool(volume_accelerated and rsi_recovering)

        # ==========================================
        # 3. المحرك الثالث: كتل المؤسسات وامتصاص البيع (اختياري / Boost)
        # ==========================================
        # فحص وجود ذيل سفلي طويل (امتصاص بيع) في إحدى الشموع الثلاث الأخيرة
        has_absorption_wick = False
        for idx in [-1, -2, -3]:
            bar = df_15m.iloc[idx]
            high = float(bar["high"])
            low = float(bar["low"])
            open_p = float(bar["open"])
            close_p = float(bar["close"])
            candle_range = high - low
            if candle_range > 0:
                lower_wick = min(open_p, close_p) - low
                if (lower_wick / candle_range) >= 0.35:
                    has_absorption_wick = True
                    break

        # فحص كسر ترند مصغر (Micro Shift صاعد)
        recent_swing_high = float(df_15m["high"].iloc[-6:-1].max())
        closed_above_swing = float(df_15m["close"].iloc[-1]) >= recent_swing_high

        e3_institutional = bool(has_absorption_wick or closed_above_swing)

        # ==========================================
        # تجميع المحركات وتحديد النتيجة بناءً على قرارك
        # ==========================================
        active_list = []
        if e1_liquidity:
            active_list.append("جدران السيولة")
        if e2_momentum:
            active_list.append("زخم المضاربين")
        if e3_institutional:
            active_list.append("كتل المؤسسات")

        active_count = len(active_list)
        active_sources_text = " + ".join(active_list) if active_list else "لا يوجد"

        # شرط القبول: على الأقل محركين (2 من 3)
        if active_count == 3:
            status = ConfluenceStatus.APPROVED
            confidence_score = 99.0
            rejection_reason = None
        elif active_count == 2:
            status = ConfluenceStatus.APPROVED
            confidence_score = 88.0
            rejection_reason = None
        elif active_count == 1:
            status = ConfluenceStatus.PRE_BREAKOUT_WATCH
            confidence_score = 65.0
            rejection_reason = "Only 1 engine active (need at least 2)"
        else:
            status = ConfluenceStatus.REJECTED
            confidence_score = 40.0
            rejection_reason = "No engines triggered"

        return ConfluenceReport(
            symbol=symbol,
            status=status,
            active_engines_count=active_count,
            active_sources=active_sources_text,
            confidence_score=confidence_score,
            engine_1_liquidity_active=e1_liquidity,
            engine_2_momentum_active=e2_momentum,
            engine_3_institutional_active=e3_institutional,
            rejection_reason=rejection_reason
        )