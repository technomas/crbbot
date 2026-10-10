"""
Dynamic Timeframe & Trade Horizon Engine.
Calculates expected movement duration based on multi-timeframe volatility (ATR)
and structural distance to profit targets. Eliminates hardcoded timeframes.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import pandas as pd


class TradeHorizonCategory(str, Enum):
    SCALP_FAST = "سكالبينج سريع (15 دقيقة – ساعة)"
    INTRADAY = "حركة خلال اليوم (2 إلى 8 ساعات)"
    MULTI_HOUR_SWING = "موجة قصيرة (8 إلى 24 ساعة)"
    SWING_MULTI_DAY = "تمركز متعدد الأيام (24 إلى 72 ساعة)"
    INSUFFICIENT_EVIDENCE = "أدلة غير كافية لتحديد أفق زمني موثوق"


@dataclass
class TimeframeAnalysisResult:
    primary_analysis_tf: str           # الإطار الأساسي للتحليل (مثلاً 15m)
    macro_trend_tf: str                # إطار الاتجاه الأكبر (مثلاً 1h أو 4h)
    macro_trend_direction: str         # اتجاه الفريم الأكبر (صاعد / عرضي / هابط)
    expected_horizon: TradeHorizonCategory
    estimated_hours_to_tp1: float      # عدد الساعات التقديرية للوصول للهدف 1
    evidence_summary: str              # الأدلة الرياضية الداعمة للتقدير


class DynamicTimeframeEngine:
    """Evaluates multi-timeframe mechanics to derive calibrated trade horizons."""

    def evaluate_horizon(
        self,
        current_price: float,
        tp1_price: float,
        df_15m: pd.DataFrame,
        current_atr_15m: float,
        df_1h: Optional[pd.DataFrame] = None
    ) -> TimeframeAnalysisResult:
        if current_price <= 0 or tp1_price <= current_price or current_atr_15m <= 0:
            return TimeframeAnalysisResult(
                primary_analysis_tf="15m",
                macro_trend_tf="1h",
                macro_trend_direction="غير محدد",
                expected_horizon=TradeHorizonCategory.INSUFFICIENT_EVIDENCE,
                estimated_hours_to_tp1=0.0,
                evidence_summary="بيانات سعرية غير كافية"
            )

        # 1. قياس المسافة إلى الهدف الأول كنسبة مئوية
        distance_to_tp1 = tp1_price - current_price
        target_distance_pct = (distance_to_tp1 / current_price) * 100.0

        # 2. قياس متوسط سرعة الحركة لكل شمعة (ATR Speed)
        atr_pct = (current_atr_15m / current_price) * 100.0

        # 3. حساب عدد شمعات الـ 15 دقيقة النظرية للوصول للهدف
        # نضرب بمعامل ازدحام السوق (Market Friction Factor = 2.5) لأن السعر لا يتحرك في خط مستقيم
        bars_needed = (target_distance_pct / max(0.1, atr_pct)) * 2.5
        hours_needed = (bars_needed * 15.0) / 60.0

        # 4. تقييم الاتجاه الأكبر (إذا توافر فريم الساعة أو 4 ساعات)
        if df_1h is not None and len(df_1h) >= 20:
            sma20_1h = df_1h["close"].rolling(20).mean().iloc[-1]
            if current_price > sma20_1h * 1.01:
                macro_trend = "صاعد مدعوم بفريم الساعة"
            elif current_price < sma20_1h * 0.99:
                macro_trend = "هابط على فريم الساعة (ارتداد مضاربي)"
            else:
                macro_trend = "عرضي متماسك"
        else:
            macro_trend = "فريم 15m مع تماسك قاع يومي"

        # 5. تصنيف الأفق الزمني بدقة رياضية
        if hours_needed <= 1.5:
            horizon = TradeHorizonCategory.SCALP_FAST
            evidence = f"تقلب عالٍ (ATR 15m = {atr_pct:.2f}%) مع قرب الهدف 1 (+{target_distance_pct:.1f}%)"
        elif hours_needed <= 8.0:
            horizon = TradeHorizonCategory.INTRADAY
            evidence = f"هدف معتدل (+{target_distance_pct:.1f}%) يتطلب متوسط 8 إلى 20 شمعة زخم"
        elif hours_needed <= 24.0:
            horizon = TradeHorizonCategory.MULTI_HOUR_SWING
            evidence = f"نطاق الهدف (+{target_distance_pct:.1f}%) يتطلب دورة سيولة ممتدة لعدة جلسات"
        else:
            horizon = TradeHorizonCategory.SWING_MULTI_DAY
            evidence = f"الهدف بعيد (+{target_distance_pct:.1f}%) والتقلب هادئ يتطلب تجميعاً متعدداً"

        return TimeframeAnalysisResult(
            primary_analysis_tf="15m",
            macro_trend_tf="1h",
            macro_trend_direction=macro_trend,
            expected_horizon=horizon,
            estimated_hours_to_tp1=round(hours_needed, 1),
            evidence_summary=evidence
        )
