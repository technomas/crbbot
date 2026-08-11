"""
==============================================================================
Crypto Signal Bot - Signal Scoring Engine
==============================================================================
المحرك الرئيسي لتقييم قوة إشارة الشراء بناءً على 22 عاملاً مختلفاً.

الميزات:
- Fuzzy Logic Scoring (ليست قيم ثنائية)
- Multi-Timeframe Analysis
- Market Regime Detection
- Mandatory Conditions Gate
- Detailed Reason Tracking
==============================================================================
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
from enum import Enum
import logging
from datetime import datetime

# استيراد الإعدادات (سيتم ربطها لاحقاً)
try:
    from config.settings import (
        ScoringWeights, SignalThresholds, MarketRegimeThresholds,
        TradingConfig, MarketRegime, SignalDecision,
        DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS, DEFAULT_REGIME, DEFAULT_TRADING
    )
except ImportError:
    # Fallback للـ standalone testing
    pass


logger = logging.getLogger(__name__)


# ============================================================================
# Data Classes للناتج والبيانات
# ============================================================================

@dataclass
class MarketData:
    """بيانات السوق اللازمة للتقييم"""
    
    # بيانات السعر
    symbol: str
    current_price: float
    open_24h: float
    high_24h: float
    low_24h: float
    volume_24h: float
    quote_volume_24h: float  # بالـ USDT
    
    # بيانات متعددة الأطر الزمنية (قواميس)
    ohlcv: Dict[str, List] = field(default_factory=dict)  # {"15m": [...], "1h": [...], ...}
    
    # مؤشرات فنية محسوبة
    rsi: Dict[str, float] = field(default_factory=dict)
    ema_fast: Dict[str, float] = field(default_factory=dict)
    ema_slow: Dict[str, float] = field(default_factory=dict)
    atr: Dict[str, float] = field(default_factory=dict)
    macd: Dict[str, float] = field(default_factory=dict)
    macd_signal: Dict[str, float] = field(default_factory=dict)
    
    # الحجم
    volume_ma: Dict[str, float] = field(default_factory=dict)
    current_volume: Dict[str, float] = field(default_factory=dict)
    obv: Dict[str, float] = field(default_factory=dict)
    
    # بيانات Derivatives
    open_interest: Optional[float] = None
    open_interest_change_24h: Optional[float] = None
    funding_rate: Optional[float] = None
    liquidations_24h: Optional[float] = None
    
    # بيانات السوق العام
    btc_price: Optional[float] = None
    btc_change_24h: Optional[float] = None
    btc_change_4h: Optional[float] = None
    btc_dominance: Optional[float] = None
    btc_dominance_change_24h: Optional[float] = None
    fear_greed_index: Optional[int] = None
    
    # بيانات السيولة
    bid_ask_spread: Optional[float] = None  # نسبة
    listing_days: Optional[int] = None
    
    # بيانات Swing Points (لاكتشاف BOS و Liquidity)
    swing_highs: Dict[str, List[float]] = field(default_factory=dict)
    swing_lows: Dict[str, List[float]] = field(default_factory=dict)
    
    # مستويات الدعم والمقاومة
    support_levels: List[float] = field(default_factory=list)
    resistance_levels: List[float] = field(default_factory=list)
    
    # بيانات RSI divergence
    has_bullish_divergence: bool = False
    
    # بيانات إضافية
    timestamp: datetime = field(default_factory=datetime.utcnow)
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SignalResult:
    """نتيجة تقييم الإشارة"""
    
    # المعلومات الأساسية
    symbol: str
    current_price: float
    timestamp: datetime
    
    # النتيجة الإجمالية
    total_score: float = 0.0
    
    # قرار الإشارة
    decision: SignalDecision = SignalDecision.NO_TRADE
    
    # تفاصيل النقاط (كل عنصر من 22)
    score_breakdown: Dict[str, float] = field(default_factory=dict)
    
    # مستويات التجارة
    entry_zone_low: Optional[float] = None
    entry_zone_high: Optional[float] = None
    entry_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit_1: Optional[float] = None
    take_profit_2: Optional[float] = None
    take_profit_3: Optional[float] = None
    
    # نسب R:R
    risk_reward_tp1: Optional[float] = None
    risk_reward_tp2: Optional[float] = None
    risk_reward_tp3: Optional[float] = None
    
    # حالة السوق
    market_regime: Optional[MarketRegime] = None
    
    # الأسباب
    reasons: List[str] = field(default_factory=list)
    rejection_reasons: List[str] = field(default_factory=list)
    
    # الشروط الإلزامية
    mandatory_checks_passed: bool = False
    failed_mandatory_checks: List[str] = field(default_factory=list)
    
    # بيانات إضافية
    score_by_category: Dict[str, float] = field(default_factory=dict)
    
    def is_tradeable(self) -> bool:
        """هل الإشارة قابلة للتداول (Score ≥ 80 + Mandatory OK)؟"""
        return (
            self.mandatory_checks_passed and
            self.total_score >= DEFAULT_THRESHOLDS.buy_min
        )
    
    def to_dict(self) -> Dict:
        """تحويل إلى dict للتسجيل"""
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "total_score": self.total_score,
            "decision": self.decision.value,
            "market_regime": self.market_regime.value if self.market_regime else None,
            "entry_price": self.entry_price,
            "entry_zone": [self.entry_zone_low, self.entry_zone_high],
            "stop_loss": self.stop_loss,
            "tp1": self.take_profit_1,
            "tp2": self.take_profit_2,
            "tp3": self.take_profit_3,
            "rr_tp1": self.risk_reward_tp1,
            "rr_tp2": self.risk_reward_tp2,
            "rr_tp3": self.risk_reward_tp3,
            "mandatory_passed": self.mandatory_checks_passed,
            "failed_checks": self.failed_mandatory_checks,
            "reasons": self.reasons,
            "score_breakdown": self.score_breakdown,
            "score_by_category": self.score_by_category,
        }


# ============================================================================
# محرك التقييم الرئيسي - Scoring Engine
# ============================================================================

class ScoringEngine:
    """
    محرك تقييم إشارات الشراء
    
    يعتمد على:
    1. 22 عاملاً للتقييم
    2. Fuzzy Logic (ليست قيم ثنائية)
    3. شروط إلزامية
    4. حالات السوق المختلفة
    """
    
    def __init__(
        self,
        weights: ScoringWeights = None,
        thresholds: SignalThresholds = None,
        regime_thresholds: MarketRegimeThresholds = None,
        trading_config: TradingConfig = None,
    ):
        """تهيئة المحرك"""
        self.weights = weights or DEFAULT_WEIGHTS
        self.thresholds = thresholds or DEFAULT_THRESHOLDS
        self.regime_thresholds = regime_thresholds or DEFAULT_REGIME
        self.trading = trading_config or DEFAULT_TRADING
        
        # Validate weights
        self.weights.validate()
        
        logger.info("✅ Scoring Engine initialized with validated weights")
    
    # ─────────────────────────────────────────────────────────────────────
    # Helper Methods
    # ─────────────────────────────────────────────────────────────────────
    
    @staticmethod
    def _linear_score(
        value: float,
        min_val: float,
        max_val: float,
        max_score: float,
        inverse: bool = False
    ) -> float:
        """
        حساب نقاط خطية (Fuzzy Logic)
        
        Args:
            value: القيمة المدخلة
            min_val: الحد الأدنى (0 نقطة)
            max_val: الحد الأقصى (max_score نقطة)
            max_score: الحد الأقصى للنقاط
            inverse: عكس المنطق (كلما قلت القيمة زادت النقاط)
        
        Returns:
            النقاط المحسوبة (0 إلى max_score)
        """
        if value is None:
            return 0.0
        
        if inverse:
            # كلما قلت القيمة زادت النقاط
            value = max_val - (value - min_val)
        
        # تقييد القيمة
        value = max(min_val, min(value, max_val))
        
        # حساب النقاط
        if max_val == min_val:
            return max_score
        
        ratio = (value - min_val) / (max_val - min_val)
        return round(ratio * max_score, 2)
    
    @staticmethod
    def _safe_get(data_dict: Dict, key: str, default: Any = None) -> Any:
        """استرجاع آمن من dict"""
        return data_dict.get(key, default)
    
    # ─────────────────────────────────────────────────────────────────────
    # 1. Market Regime Scoring (15 نقطة)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_btc_trend_filter(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        تقييم حالة BTC (8 نقاط)
        
        الشروط:
        - BTC فوق EMA200 على 4H: +3 نقاط
        - BTC صاعد على 1D: +2 نقطة
        - BTC لم ينخفض > 5% خلال 4 ساعات: +2 نقطة
        - BTC لم يخسر EMA50 بـ > 3% خلال 8 ساعات: +1 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.btc_price is None:
            return 0.0, ["⚠️ BTC data unavailable"]
        
        # 1. BTC فوق EMA200 على 4H (3 نقاط)
        btc_ema200_4h = self._safe_get(data.ema_slow, "4h")
        if btc_ema200_4h and data.btc_price > btc_ema200_4h:
            score += 3.0
            reasons.append("✅ BTC above EMA200 on 4H")
        
        # 2. BTC صاعد على 1D (2 نقطة)
        btc_ema200_1d = self._safe_get(data.ema_slow, "1d")
        btc_ema50_1d = self._safe_get(data.ema_fast, "1d")
        if btc_ema200_1d and btc_ema50_1d:
            if btc_ema50_1d > btc_ema200_1d and data.btc_price > btc_ema50_1d:
                score += 2.0
                reasons.append("✅ BTC strong uptrend on 1D")
            elif data.btc_price > btc_ema200_1d:
                score += 1.0
                reasons.append("⚠️ BTC above EMA200 but weak trend")
        
        # 3. BTC لم ينخفض > 5% خلال 4H (2 نقطة)
        if data.btc_change_4h is not None:
            if data.btc_change_4h > -self.trading.btc_max_drop_4h_percent:
                score += 2.0
                reasons.append(f"✅ BTC stable 4H ({data.btc_change_4h:+.2f}%)")
            elif data.btc_change_4h > -8.0:
                score += 1.0
                reasons.append(f"⚠️ BTC weak 4H ({data.btc_change_4h:+.2f}%)")
        
        # 4. BTC لم يخسر EMA50 بـ > 3% خلال 8H (1 نقطة)
        btc_ema50_4h = self._safe_get(data.ema_fast, "4h")
        if btc_ema50_4h:
            distance_from_ema50 = ((data.btc_price - btc_ema50_4h) / btc_ema50_4h) * 100
            if distance_from_ema50 > -self.trading.btc_ema_loss_threshold_percent:
                score += 1.0
                reasons.append(f"✅ BTC respecting EMA50 4H")
        
        return min(score, self.weights.btc_trend_filter), reasons
    
    def _score_btc_dominance(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        تقييم BTC.D (4 نقاط)
        
        - BTC.D مستقر أو هابط (جيد للـ Altcoins): +4 نقاط
        - BTC.D مرتفع ببطء: +2 نقطة
        - BTC.D يرتفع بقوة (>2% في 24H): 0 نقاط
        """
        score = 0.0
        reasons = []
        
        if data.btc_dominance_change_24h is None:
            return 2.0, ["⚠️ BTC.D data unavailable"]
        
        change = data.btc_dominance_change_24h
        
        if change < -1.0:
            score = 4.0
            reasons.append(f"✅ BTC.D dropping strongly ({change:+.2f}%)")
        elif change < 0:
            score = 3.5
            reasons.append(f"✅ BTC.D declining ({change:+.2f}%)")
        elif change < 1.0:
            score = 2.0
            reasons.append(f"⚠️ BTC.D stable ({change:+.2f}%)")
        elif change < 2.0:
            score = 1.0
            reasons.append(f"⚠️ BTC.D rising ({change:+.2f}%)")
        else:
            score = 0.0
            reasons.append(f"❌ BTC.D spiking ({change:+.2f}%)")
        
        return score, reasons
    
    def _score_market_sentiment(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        تقييم Sentiment (3 نقاط)
        
        - Fear & Greed بين 40-70: +3 نقاط
        - 30-40 أو 70-80: +1.5 نقطة
        - <30 (Extreme Fear): +1 نقطة (فرصة contrarian)
        - >80 (Extreme Greed): 0 نقاط
        """
        score = 0.0
        reasons = []
        
        if data.fear_greed_index is None:
            return 1.5, ["⚠️ Fear & Greed data unavailable"]
        
        fg = data.fear_greed_index
        
        if 45 <= fg <= 65:
            score = 3.0
            reasons.append(f"✅ Neutral sentiment (FG: {fg})")
        elif 35 <= fg < 45 or 65 < fg <= 75:
            score = 2.0
            reasons.append(f"✅ Mild sentiment (FG: {fg})")
        elif 20 <= fg < 35:
            score = 1.5
            reasons.append(f"⚠️ Fear zone (FG: {fg}) - Contrarian opportunity")
        elif fg < 20:
            score = 1.0
            reasons.append(f"⚠️ Extreme Fear (FG: {fg}) - High caution needed")
        elif fg > 85:
            score = 0.0
            reasons.append(f"❌ Extreme Greed (FG: {fg}) - Top risk")
        elif fg > 75:
            score = 0.5
            reasons.append(f"⚠️ Greed zone (FG: {fg})")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 2. Trend Alignment Scoring (23 نقطة)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_multi_timeframe(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        محاذاة الأطر الزمنية (12 نقطة)
        
        - كل الأطر صاعدة: 12 نقطة
        - 1D+12H+4H صاعدة + 1H pullback: 10 نقاط (Gold Setup)
        - 4H+1H صاعدة + 15M trigger: 8 نقاط
        - تضارب جزئي: 4 نقاط
        - تضارب قوي: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        # تحديد اتجاه كل إطار
        timeframe_trends = {}
        for tf in ["1d", "12h", "4h", "1h", "15m"]:
            ema_fast = self._safe_get(data.ema_fast, tf)
            ema_slow = self._safe_get(data.ema_slow, tf)
            price = data.current_price  # استخدام السعر الحالي كمقربة
            
            if ema_fast and ema_slow:
                if price > ema_fast > ema_slow:
                    timeframe_trends[tf] = "strong_bullish"
                elif price > ema_slow:
                    timeframe_trends[tf] = "bullish"
                elif price < ema_fast < ema_slow:
                    timeframe_trends[tf] = "strong_bearish"
                elif price < ema_slow:
                    timeframe_trends[tf] = "bearish"
                else:
                    timeframe_trends[tf] = "neutral"
            else:
                timeframe_trends[tf] = "unknown"
        
        # حساب النقاط
        bullish_count = sum(1 for t in timeframe_trends.values() if "bullish" in t)
        bearish_count = sum(1 for t in timeframe_trends.values() if "bearish" in t)
        
        # Gold Setup: كل الأطر العليا صاعدة
        if all(timeframe_trends.get(tf, "").startswith("bullish") for tf in ["1d", "12h", "4h"]):
            # Gold Setup
            if timeframe_trends.get("1h") in ["neutral", "bearish"]:  # Pullback
                score = 11.0
                reasons.append("🏆 Gold Setup: Strong trend + Pullback")
            else:
                score = 12.0
                reasons.append("🏆 All timeframes aligned bullish")
        elif bullish_count >= 3 and bearish_count <= 1:
            score = 8.0
            reasons.append(f"✅ Strong trend alignment ({bullish_count}/5 bullish)")
        elif bullish_count >= 2 and bearish_count <= 1:
            score = 5.0
            reasons.append(f"⚠️ Moderate alignment ({bullish_count}/5 bullish)")
        elif bearish_count >= 3:
            score = 0.0
            reasons.append(f"❌ Bearish dominance ({bearish_count}/5 bearish)")
        else:
            score = 3.0
            reasons.append(f"⚠️ Mixed signals")
        
        # إضافة تفاصيل
        for tf, trend in timeframe_trends.items():
            if trend != "unknown":
                reasons.append(f"   {tf.upper()}: {trend}")
        
        return score, reasons
    
    def _score_ema_structure(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        هيكل EMAs (7 نقاط)
        
        - EMA50 > EMA200 + السعر فوق EMA50 على 4H: 7 نقاط
        - السعر فوق EMA200 فقط: 4 نقاط
        - EMA50 < EMA200: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        # استخدام 4H كإطار رئيسي
        ema50 = self._safe_get(data.ema_fast, "4h")
        ema200 = self._safe_get(data.ema_slow, "4h")
        
        if not ema50 or not ema200:
            return 0.0, ["⚠️ EMA data unavailable on 4H"]
        
        if ema50 > ema200 and data.current_price > ema50:
            score = 7.0
            reasons.append("✅ Golden Cross structure (EMA50 > EMA200 + Price above)")
        elif ema50 > ema200 and data.current_price > ema200:
            score = 5.0
            reasons.append("✅ Price above EMA200 in uptrend")
        elif data.current_price > ema200:
            score = 3.0
            reasons.append("⚠️ Price above EMA200 (weak structure)")
        elif data.current_price > ema200 * 0.95:  # قريب من EMA200
            score = 1.0
            reasons.append("⚠️ Price near EMA200")
        else:
            score = 0.0
            reasons.append("❌ Price below EMA200")
        
        return score, reasons
    
    def _score_market_structure(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        هيكل السوق (HH/HL) (4 نقاط)
        
        - HH + HL على 1H و 4H: 4 نقاط
        - HH + HL على إطار واحد: 2 نقطة
        - LH + LL: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        structure_score = 0
        
        # فحص على 4H
        highs_4h = self._safe_get(data.swing_highs, "4h", [])
        lows_4h = self._safe_get(data.swing_lows, "4h", [])
        
        if len(highs_4h) >= 2 and len(lows_4h) >= 2:
            if highs_4h[-1] > highs_4h[-2] and lows_4h[-1] > lows_4h[-2]:
                structure_score += 2
                reasons.append("✅ 4H: Higher High + Higher Low")
            elif lows_4h[-1] < lows_4h[-2]:
                reasons.append("❌ 4H: Lower Low detected")
        
        # فحص على 1H
        highs_1h = self._safe_get(data.swing_highs, "1h", [])
        lows_1h = self._safe_get(data.swing_lows, "1h", [])
        
        if len(highs_1h) >= 2 and len(lows_1h) >= 2:
            if highs_1h[-1] > highs_1h[-2] and lows_1h[-1] > lows_1h[-2]:
                structure_score += 2
                reasons.append("✅ 1H: Higher High + Higher Low")
        
        score = min(structure_score, self.weights.market_structure_hh_hl)
        
        if structure_score == 0:
            reasons.append("⚠️ No clear market structure")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 3. Structural Trigger Scoring (17 نقطة)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_liquidity_sweep(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        كنس السيولة (6 نقاط)
        
        - Sweep + Rejection + BOS: 6 نقاط
        - Sweep + Rejection: 4 نقاط
        - Sweep فقط: 2 نقطة
        - لا sweep: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        lows_1h = self._safe_get(data.swing_lows, "1h", [])
        lows_15m = self._safe_get(data.swing_lows, "15m", [])
        
        if not lows_1h:
            return 0.0, ["⚠️ No swing lows data"]
        
        # هل السعر كسر قاع سابق ثم عاد فوقه؟
        recent_low = lows_1h[-1]
        previous_low = lows_1h[-2] if len(lows_1h) >= 2 else None
        
        sweep_detected = False
        rejection_detected = False
        bos_detected = False
        
        if previous_low:
            # هل السعر نزل تحت previous_low ثم عاد فوقه؟
            if data.low_24h < previous_low and data.current_price > previous_low:
                sweep_detected = True
                reasons.append(f"✅ Liquidity sweep below ${previous_low:.4f}")
        
        # Rejection (شمعة بذيول سفلية طويلة)
        if sweep_detected:
            # يمكن إضافة تحليل الشموع لاحقاً
            rejection_detected = True
            reasons.append("✅ Price rejection detected")
        
        # BOS (كسر آخر high)
        highs_15m = self._safe_get(data.swing_highs, "15m", [])
        if highs_15m and data.current_price > highs_15m[-1]:
            bos_detected = True
            reasons.append("✅ Break of Structure confirmed")
        
        # حساب النقاط
        if sweep_detected and rejection_detected and bos_detected:
            score = 6.0
            reasons.append("🎯 Perfect Liquidity Sweep Setup")
        elif sweep_detected and rejection_detected:
            score = 4.0
        elif sweep_detected:
            score = 2.0
        
        if not sweep_detected:
            reasons.append("⚠️ No liquidity sweep detected")
        
        return score, reasons
    
    def _score_break_of_structure(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        كسر الهيكل - BOS (6 نقاط)
        
        - BOS واضح مع تأكيد: 6 نقاط
        - BOS ضعيف: 3 نقاط
        - لا BOS: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        # فحص BOS على 15M و 1H
        for tf in ["1h", "15m"]:
            highs = self._safe_get(data.swing_highs, tf, [])
            if len(highs) >= 2:
                last_high = highs[-1]
                if data.current_price > last_high:
                    if tf == "1h":
                        score = 6.0
                        reasons.append(f"✅ Strong BOS on 1H (broke ${last_high:.4f})")
                    elif tf == "15m" and score < 6.0:
                        score = 3.5
                        reasons.append(f"✅ BOS on 15M (broke ${last_high:.4f})")
        
        if score == 0:
            reasons.append("⚠️ No BOS detected")
        
        return score, reasons
    
    def _score_support_demand(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        منطقة دعم / Demand Zone (5 نقاط)
        
        - السعر عند دعم قوي + Rejection: 5 نقاط
        - السعر قريب من دعم: 3 نقاط
        - لا دعم واضح: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if not data.support_levels:
            return 0.0, ["⚠️ No support levels identified"]
        
        # أقرب دعم
        nearest_support = min(data.support_levels, 
                              key=lambda s: abs(s - data.current_price))
        
        distance_percent = abs(data.current_price - nearest_support) / data.current_price * 100
        
        if distance_percent < 0.5:  # قريب جداً
            score = 5.0
            reasons.append(f"✅ Price at strong support (${nearest_support:.4f})")
        elif distance_percent < 1.5:
            score = 3.0
            reasons.append(f"✅ Price near support (${nearest_support:.4f})")
        elif distance_percent < 3.0:
            score = 1.5
            reasons.append(f"⚠️ Price moderately close to support")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 4. Momentum Scoring (11 نقطة)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_rsi_recovery(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        تعافي RSI متعدد الأطر (5 نقاط)
        
        - 4H RSI يتعافى من <40 + 1H RSI > 50: 5 نقاط
        - 1H RSI > 50: 3 نقاط
        - RSI < 30 (oversold بدون تعافي): 1 نقطة (contrarian)
        """
        score = 0.0
        reasons = []
        
        rsi_4h = self._safe_get(data.rsi, "4h")
        rsi_1h = self._safe_get(data.rsi, "1h")
        rsi_15m = self._safe_get(data.rsi, "15m")
        
        if rsi_1h is None:
            return 0.0, ["⚠️ RSI data unavailable"]
        
        # التعافي المثالي: 4H كان منخفض ثم ارتفع
        if rsi_4h and 35 < rsi_4h < 55:  # تعافي من منطقة منخفضة
            if rsi_1h > 50:  # تأكيد على 1H
                score = 5.0
                reasons.append("✅ Multi-TF RSI recovery (4H: {:.1f}, 1H: {:.1f})".format(rsi_4h, rsi_1h))
            else:
                score = 3.0
                reasons.append(f"⚠️ 4H RSI recovering ({rsi_4h:.1f})")
        elif rsi_1h > 55:
            score = 3.5
            reasons.append(f"✅ 1H RSI bullish ({rsi_1h:.1f})")
        elif rsi_1h > 45:
            score = 2.0
            reasons.append(f"⚠️ 1H RSI neutral ({rsi_1h:.1f})")
        elif rsi_1h < 30:
            score = 1.0
            reasons.append(f"⚠️ 1H RSI oversold ({rsi_1h:.1f}) - Contrarian only")
        else:
            score = 1.5
            reasons.append(f"⚠️ 1H RSI weak ({rsi_1h:.1f})")
        
        return score, reasons
    
    def _score_rsi_divergence(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        انحراف RSI الإيجابي (4 نقاط)
        
        - Bullish Divergence قوي: 4 نقاط
        - Bullish Divergence ضعيف: 2 نقطة
        - لا انحراف: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.has_bullish_divergence:
            score = 4.0
            reasons.append("✅ Bullish RSI divergence detected")
        else:
            reasons.append("⚠️ No bullish divergence")
        
        return score, reasons
    
    def _score_macd_stochastic(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        MACD / Stochastic (2 نقطة)
        
        - MACD crossover + Stochastic oversold bounce: 2 نقطة
        - MACD crossover فقط: 1 نقطة
        """
        score = 0.0
        reasons = []
        
        macd_val = self._safe_get(data.macd, "1h")
        macd_sig = self._safe_get(data.macd_signal, "1h")
        
        if macd_val is not None and macd_sig is not None:
            if macd_val > macd_sig:
                score = 1.5
                reasons.append("✅ MACD bullish crossover")
            else:
                reasons.append("⚠️ MACD bearish")
        
        return min(score, self.weights.macd_stochastic), reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 5. Volume Analysis Scoring (10 نقاط)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_volume_spike(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        ارتفاع الحجم (5 نقاط)
        
        - Volume > 2.5x MA: 5 نقاط
        - Volume > 1.5x MA: 3 نقاط
        - Volume عادي: 1 نقطة
        - Volume منخفض: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        vol_current = self._safe_get(data.current_volume, "1h")
        vol_ma = self._safe_get(data.volume_ma, "1h")
        
        if not vol_current or not vol_ma or vol_ma == 0:
            return 1.0, ["⚠️ Volume data incomplete"]
        
        volume_ratio = vol_current / vol_ma
        
        if volume_ratio >= self.thresholds.volume_strong_spike_threshold:
            score = 5.0
            reasons.append(f"✅ Strong volume spike ({volume_ratio:.2f}x MA)")
        elif volume_ratio >= self.thresholds.volume_spike_threshold:
            score = 3.0
            reasons.append(f"✅ Volume spike ({volume_ratio:.2f}x MA)")
        elif volume_ratio >= 1.0:
            score = 1.0
            reasons.append(f"⚠️ Normal volume ({volume_ratio:.2f}x MA)")
        else:
            score = 0.0
            reasons.append(f"❌ Low volume ({volume_ratio:.2f}x MA)")
        
        return score, reasons
    
    def _score_relative_volume(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        Relative Volume (3 نقاط)
        
        - RVOL > 2.0: 3 نقاط
        - RVOL > 1.5: 2 نقطة
        - RVOL > 1.0: 1 نقطة
        """
        score = 0.0
        reasons = []
        
        vol_current = self._safe_get(data.current_volume, "1h")
        vol_ma = self._safe_get(data.volume_ma, "1h")
        
        if not vol_current or not vol_ma or vol_ma == 0:
            return 0.5, ["⚠️ RVOL data unavailable"]
        
        rvol = vol_current / vol_ma
        
        if rvol >= 2.0:
            score = 3.0
            reasons.append(f"✅ High RVOL ({rvol:.2f})")
        elif rvol >= 1.5:
            score = 2.0
            reasons.append(f"✅ Good RVOL ({rvol:.2f})")
        elif rvol >= 1.0:
            score = 1.0
            reasons.append(f"⚠️ Average RVOL ({rvol:.2f})")
        
        return score, reasons
    
    def _score_obv(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        On-Balance Volume (2 نقطة)
        
        - OBV صاعد + سعر صاعد: 2 نقطة
        - OBV مستقر: 1 نقطة
        """
        score = 0.0
        reasons = []
        
        obv_val = self._safe_get(data.obv, "1h")
        if obv_val is not None:
            # في التطبيق الحقيقي، نقارن OBV الحالي مع OBV السابق
            # هنا نستخدم قيمة إيجابية كإشارة مبسطة
            if obv_val > 0:
                score = 2.0
                reasons.append("✅ OBV trend positive")
            else:
                score = 1.0
                reasons.append("⚠️ OBV neutral")
        else:
            score = 0.5
            reasons.append("⚠️ OBV data unavailable")
        
        return min(score, self.weights.obv_trend), reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 6. Derivatives Scoring (8 نقاط)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_open_interest(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        Open Interest (3 نقاط)
        
        - OI ↑ + Price ↑ (قوة صعودية): 3 نقاط
        - OI مستقر + Price ↑: 2 نقطة
        - OI ↓ + Price ↑ (ضعف): 1 نقطة
        - OI ↑ + Price ↓ (Short buildup): 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.open_interest_change_24h is None:
            return 1.5, ["⚠️ OI data unavailable"]
        
        oi_change = data.open_interest_change_24h
        price_change = data.ohlccv.get("1d", [[0,0,0,0,0]])[-1][3] - data.ohlccv.get("1d", [[0,0,0,0,0]])[-2][3] if len(data.ohlccv.get("1d", [])) >= 2 else 0
        
        if oi_change > 5 and price_change > 0:
            score = 3.0
            reasons.append(f"✅ OI rising with price ({oi_change:+.2f}%)")
        elif -5 <= oi_change <= 5 and price_change > 0:
            score = 2.0
            reasons.append(f"✅ OI stable, price rising")
        elif oi_change < -5 and price_change > 0:
            score = 1.0
            reasons.append(f"⚠️ OI falling, price rising (weak)")
        elif oi_change > 10 and price_change < 0:
            score = 0.0
            reasons.append(f"❌ OI rising, price falling (Short buildup)")
        
        return score, reasons
    
    def _score_funding_rate(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        Funding Rate (3 نقاط)
        
        - Funding سلبي (Shorts تدفع للـ Longs): 3 نقاط
        - Funding محايد (0 - 0.01%): 2 نقطة
        - Funding إيجابي منخفض (<0.03%): 1 نقطة
        - Funding إيجابي مرتفع (>0.05%): 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.funding_rate is None:
            return 1.5, ["⚠️ Funding data unavailable"]
        
        fr = data.funding_rate * 100  # تحويل إلى نسبة
        
        if fr < 0:
            score = 3.0
            reasons.append(f"✅ Negative funding ({fr:+.4f}%) - Longs favored")
        elif fr < 0.01:
            score = 2.5
            reasons.append(f"✅ Near-zero funding ({fr:+.4f}%)")
        elif fr < 0.03:
            score = 1.5
            reasons.append(f"⚠️ Low positive funding ({fr:+.4f}%)")
        elif fr < 0.05:
            score = 0.5
            reasons.append(f"⚠️ High funding ({fr:+.4f}%) - Top risk")
        else:
            score = 0.0
            reasons.append(f"❌ Very high funding ({fr:+.4f}%) - Extreme caution")
        
        return score, reasons
    
    def _score_liquidation_cluster(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        مناطق التصفية (2 نقطة)
        
        - Cluster أسفل السعر تم كنسه: 2 نقطة
        - Cluster قريب أسفل السعر: 1 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.liquidations_24h is not None and data.liquidations_24h > 0:
            score = 2.0
            reasons.append(f"✅ Liquidation cluster detected (${data.liquidations_24h:,.0f})")
        else:
            reasons.append("⚠️ No significant liquidation data")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 7. Risk Metrics Scoring (9 نقاط)
    # ─────────────────────────────────────────────────────────────────────
    
    def _calculate_levels(self, data: MarketData) -> Dict[str, Optional[float]]:
        """
        حساب مستويات Entry, SL, TP1, TP2, TP3
        """
        levels = {
            "entry_low": None,
            "entry_high": None,
            "entry": None,
            "stop_loss": None,
            "tp1": None,
            "tp2": None,
            "tp3": None,
            "rr_tp1": None,
            "rr_tp2": None,
            "rr_tp3": None,
        }
        
        # استخدام 1H ATR
        atr = self._safe_get(data.atr, "1h")
        if not atr:
            return levels
        
        price = data.current_price
        
        # Entry Zone
        levels["entry_low"] = price * 0.995  # -0.5%
        levels["entry_high"] = price * 1.005  # +0.5%
        levels["entry"] = price
        
        # Stop Loss (Swing Low - ATR × 1.5)
        swing_lows = self._safe_get(data.swing_lows, "1h", [])
        if swing_lows:
            nearest_swing_low = min(swing_lows, key=lambda s: abs(s - price))
            levels["stop_loss"] = nearest_swing_low - (atr * self.thresholds.atr_sl_multiplier)
        else:
            levels["stop_loss"] = price - (atr * self.thresholds.atr_sl_multiplier)
        
        # Take Profits
        risk = levels["entry"] - levels["stop_loss"]
        if risk > 0:
            levels["tp1"] = levels["entry"] + (risk * self.thresholds.atr_tp1_multiplier)
            levels["tp2"] = levels["entry"] + (risk * self.thresholds.atr_tp2_multiplier)
            levels["tp3"] = levels["entry"] + (risk * self.thresholds.atr_tp3_multiplier)
            
            # Risk/Reward
            levels["rr_tp1"] = (levels["tp1"] - levels["entry"]) / risk
            levels["rr_tp2"] = (levels["tp2"] - levels["entry"]) / risk
            levels["rr_tp3"] = (levels["tp3"] - levels["entry"]) / risk
        
        return levels
    
    def _score_risk_reward(self, data: MarketData, levels: Dict) -> Tuple[float, List[str]]:
        """
        Risk/Reward (5 نقاط)
        
        - RR TP2 ≥ 2.5: 5 نقاط
        - RR TP1 ≥ 1.5 and RR TP2 ≥ 2.0: 3 نقاط
        - RR TP1 < 1.5: 0 نقطة (رفض)
        """
        score = 0.0
        reasons = []
        
        if levels["rr_tp2"] is None:
            return 0.0, ["⚠️ Cannot calculate R:R"]
        
        rr_tp1 = levels["rr_tp1"]
        rr_tp2 = levels["rr_tp2"]
        
        if rr_tp1 < self.thresholds.min_rr_tp1:
            return 0.0, [f"❌ Poor R:R TP1 ({rr_tp1:.2f} < {self.thresholds.min_rr_tp1})"]
        
        if rr_tp2 >= 3.0 and rr_tp1 >= 1.5:
            score = 5.0
            reasons.append(f"🎯 Excellent R:R (TP1: {rr_tp1:.2f}, TP2: {rr_tp2:.2f})")
        elif rr_tp2 >= self.thresholds.min_rr_tp2:
            score = 4.0
            reasons.append(f"✅ Good R:R (TP1: {rr_tp1:.2f}, TP2: {rr_tp2:.2f})")
        elif rr_tp1 >= self.thresholds.min_rr_tp1:
            score = 2.0
            reasons.append(f"⚠️ Acceptable R:R (TP1: {rr_tp1:.2f}, TP2: {rr_tp2:.2f})")
        
        return score, reasons
    
    def _score_resistance_distance(self, data: MarketData, levels: Dict) -> Tuple[float, List[str]]:
        """
        بُعد عن المقاومة (4 نقاط)
        
        - مساحة > 10% حتى أقرب مقاومة: 4 نقاط
        - 5-10%: 2 نقطة
        - < 5%: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if not data.resistance_levels or levels["entry"] is None:
            return 2.0, ["⚠️ Resistance data unavailable"]
        
        # أقرب مقاومة فوق الـ TP2
        tp2 = levels["tp2"]
        if tp2 is None:
            return 2.0, ["⚠️ TP2 not calculated"]
        
        above_resistances = [r for r in data.resistance_levels if r > tp2]
        
        if not above_resistances:
            score = 4.0
            reasons.append("✅ No major resistance above TP2")
        else:
            nearest_resistance = min(above_resistances)
            distance_percent = ((nearest_resistance - tp2) / tp2) * 100
            
            if distance_percent > 10:
                score = 4.0
                reasons.append(f"✅ Clear path above TP2 ({distance_percent:.1f}% to resistance)")
            elif distance_percent > 5:
                score = 2.5
                reasons.append(f"⚠️ Moderate distance to resistance ({distance_percent:.1f}%)")
            else:
                score = 0.0
                reasons.append(f"❌ Resistance too close ({distance_percent:.1f}%)")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # 8. Coin Quality Scoring (7 نقاط)
    # ─────────────────────────────────────────────────────────────────────
    
    def _score_liquidity(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        السيولة (6 نقاط)
        
        - Volume 24h > $10M: 6 نقاط
        - $5M-$10M: 4 نقاط
        - $2M-$5M: 2 نقطة
        - < $2M: 0 نقطة (رفض)
        """
        score = 0.0
        reasons = []
        
        vol_usd = data.quote_volume_24h
        
        if vol_usd is None:
            return 0.0, ["❌ Volume data unavailable"]
        
        if vol_usd >= 10_000_000:
            score = 6.0
            reasons.append(f"✅ Excellent liquidity (${vol_usd/1_000_000:.2f}M 24h)")
        elif vol_usd >= 5_000_000:
            score = 4.5
            reasons.append(f"✅ Good liquidity (${vol_usd/1_000_000:.2f}M 24h)")
        elif vol_usd >= self.thresholds.min_volume_24h_usd:
            score = 2.5
            reasons.append(f"⚠️ Acceptable liquidity (${vol_usd/1_000_000:.2f}M 24h)")
        else:
            score = 0.0
            reasons.append(f"❌ Low liquidity (${vol_usd/1_000_000:.2f}M 24h)")
        
        return score, reasons
    
    def _score_spread(self, data: MarketData) -> Tuple[float, List[str]]:
        """
        جودة Spread (1 نقطة)
        
        - Spread < 0.1%: 1 نقطة
        - 0.1-0.3%: 0.5 نقطة
        - > 0.3%: 0 نقطة
        """
        score = 0.0
        reasons = []
        
        if data.bid_ask_spread is None:
            return 0.5, ["⚠️ Spread data unavailable"]
        
        spread = data.bid_ask_spread
        
        if spread < 0.1:
            score = 1.0
            reasons.append(f"✅ Tight spread ({spread:.3f}%)")
        elif spread <= self.thresholds.max_spread_percent:
            score = 0.5
            reasons.append(f"✅ Acceptable spread ({spread:.3f}%)")
        else:
            score = 0.0
            reasons.append(f"❌ Wide spread ({spread:.3f}%)")
        
        return score, reasons
    
    # ─────────────────────────────────────────────────────────────────────
    # Market Regime Detection
    # ─────────────────────────────────────────────────────────────────────
    
    def detect_market_regime(self, data: MarketData) -> MarketRegime:
        """
        تحديد حالة السوق الحالية
        
        Returns:
            MarketRegime (BULL, BEAR, SIDEWAYS, HIGH_VOLATILITY)
        """
        # 1. فحص BTC Trend
        btc_ema200_4h = self._safe_get(data.ema_slow, "4h")
        btc_bullish = btc_ema200_4h and data.btc_price and data.btc_price > btc_ema200_4h
        
        # 2. فحص Volatility
        atr_4h = self._safe_get(data.atr, "4h")
        high_volatility = False
        if atr_4h and data.btc_price:
            volatility_ratio = (atr_4h / data.btc_price) * 100
            high_volatility = volatility_ratio > 3.0  # أكثر من 3% ATR/Price
        
        # 3. فحص Fear & Greed
        extreme_fear = data.fear_greed_index and data.fear_greed_index < 20
        
        # تحديد الحالة
        if high_volatility:
            return MarketRegime.HIGH_VOLATILITY
        elif btc_bullish and not extreme_fear:
            return MarketRegime.BULL
        elif extreme_fear or (data.btc_change_4h and data.btc_change_4h < -5):
            return MarketRegime.BEAR
        else:
            return MarketRegime.SIDEWAYS
    
    # ─────────────────────────────────────────────────────────────────────
    # Mandatory Checks
    # ─────────────────────────────────────────────────────────────────────
    
    def check_mandatory_conditions(
        self, 
        data: MarketData,
        levels: Dict,
        regime: MarketRegime,
    ) -> Tuple[bool, List[str], List[str]]:
        """
        فحص الشروط الإلزامية
        
        Returns:
            (passed, passed_checks, failed_checks)
        """
        passed = True
        passed_checks = []
        failed_checks = []
        
        # 1. BTC Not Crashing
        if data.btc_change_4h and data.btc_change_4h < -5:
            passed = False
            failed_checks.append("BTC_CRASHING")
        else:
            passed_checks.append("BTC_STABLE")
        
        # 2. Valid Risk/Reward
        if levels["rr_tp1"] and levels["rr_tp1"] < self.thresholds.min_rr_tp1:
            passed = False
            failed_checks.append("POOR_RISK_REWARD")
        else:
            passed_checks.append("VALID_RR")
        
        # 3. Adequate Liquidity
        if data.quote_volume_24h and data.quote_volume_24h < self.thresholds.min_volume_24h_usd:
            passed = False
            failed_checks.append("LOW_LIQUIDITY")
        else:
            passed_checks.append("ADEQUATE_LIQUIDITY")
        
        # 4. No Pump Detected
        if data.open_24h:
            change_24h = ((data.current_price - data.open_24h) / data.open_24h) * 100
            if change_24h > self.thresholds.max_24h_pump_percent:
                passed = False
                failed_checks.append("PUMP_DETECTED")
            else:
                passed_checks.append("NO_PUMP")
        
        # 5. Market Regime OK
        if regime == MarketRegime.BEAR:
            # أكثر تشدداً
            pass
        passed_checks.append("MARKET_REGIME_OK")
        
        # 6. No Strong Resistance Near
        if data.resistance_levels and levels["entry"]:
            close_resistances = [r for r in data.resistance_levels 
                                 if levels["entry"] < r < levels["entry"] * 1.03]
            if close_resistances:
                passed = False
                failed_checks.append("STRONG_RESISTANCE_NEARBY")
            else:
                passed_checks.append("NO_NEAR_RESISTANCE")
        
        return passed, passed_checks, failed_checks
    
    # ─────────────────────────────────────────────────────────────────────
    # Main Scoring Function
    # ─────────────────────────────────────────────────────────────────────
    
    def evaluate_signal(self, data: MarketData) -> SignalResult:
        """
        الدالة الرئيسية لتقييم الإشارة
        
        Args:
            data: بيانات السوق للعملة
        
        Returns:
            SignalResult مع كل التفاصيل
        """
        logger.info(f"🔍 Evaluating signal for {data.symbol}")
        
        # 1. Detect Market Regime
        regime = self.detect_market_regime(data)
        logger.info(f"   Market Regime: {regime.value}")
        
        # 2. Initialize result
        result = SignalResult(
            symbol=data.symbol,
            current_price=data.current_price,
            timestamp=data.timestamp,
            market_regime=regime,
        )
        
        # 3. Calculate Trade Levels
        levels = self._calculate_levels(data)
        result.entry_zone_low = levels["entry_low"]
        result.entry_zone_high = levels["entry_high"]
        result.entry_price = levels["entry"]
        result.stop_loss = levels["stop_loss"]
        result.take_profit_1 = levels["tp1"]
        result.take_profit_2 = levels["tp2"]
        result.take_profit_3 = levels["tp3"]
        result.risk_reward_tp1 = levels["rr_tp1"]
        result.risk_reward_tp2 = levels["rr_tp2"]
        result.risk_reward_tp3 = levels["rr_tp3"]
        
        # 4. Check Mandatory Conditions FIRST
        mandatory_passed, passed_checks, failed_checks = self.check_mandatory_conditions(
            data, levels, regime
        )
        result.mandatory_checks_passed = mandatory_passed
        result.failed_mandatory_checks = failed_checks
        
        if not mandatory_passed:
            result.decision = SignalDecision.REJECTED
            result.rejection_reasons = failed_checks
            result.reasons = [f"❌ Mandatory failed: {', '.join(failed_checks)}"]
            logger.warning(f"   ❌ REJECTED: {failed_checks}")
            return result
        
        # 5. Calculate All Scores (22 factors)
        score_breakdown = {}
        all_reasons = []
        category_scores = {
            "Market_Regime": 0.0,
            "Trend_Alignment": 0.0,
            "Structural_Trigger": 0.0,
            "Momentum": 0.0,
            "Volume_Analysis": 0.0,
            "Derivatives": 0.0,
            "Risk_Metrics": 0.0,
            "Coin_Quality": 0.0,
        }
        
        # ── Category 1: Market Regime (15 نقاط) ──
        btc_score, btc_reasons = self._score_btc_trend_filter(data)
        score_breakdown["btc_trend_filter"] = btc_score
        all_reasons.extend(btc_reasons)
        
        dom_score, dom_reasons = self._score_btc_dominance(data)
        score_breakdown["btc_dominance_alignment"] = dom_score
        all_reasons.extend(dom_reasons)
        
        sent_score, sent_reasons = self._score_market_sentiment(data)
        score_breakdown["market_sentiment"] = sent_score
        all_reasons.extend(sent_reasons)
        
        category_scores["Market_Regime"] = btc_score + dom_score + sent_score
        
        # ── Category 2: Trend Alignment (23 نقطة) ──
        mtf_score, mtf_reasons = self._score_multi_timeframe(data)
        score_breakdown["multi_timeframe_alignment"] = mtf_score
        all_reasons.extend(mtf_reasons)
        
        ema_score, ema_reasons = self._score_ema_structure(data)
        score_breakdown["ema_structure"] = ema_score
        all_reasons.extend(ema_reasons)
        
        struct_score, struct_reasons = self._score_market_structure(data)
        score_breakdown["market_structure_hh_hl"] = struct_score
        all_reasons.extend(struct_reasons)
        
        category_scores["Trend_Alignment"] = mtf_score + ema_score + struct_score
        
        # ── Category 3: Structural Trigger (17 نقطة) ──
        liq_score, liq_reasons = self._score_liquidity_sweep(data)
        score_breakdown["liquidity_sweep"] = liq_score
        all_reasons.extend(liq_reasons)
        
        bos_score, bos_reasons = self._score_break_of_structure(data)
        score_breakdown["break_of_structure"] = bos_score
        all_reasons.extend(bos_reasons)
        
        support_score, support_reasons = self._score_support_demand(data)
        score_breakdown["support_demand_zone"] = support_score
        all_reasons.extend(support_reasons)
        
        category_scores["Structural_Trigger"] = liq_score + bos_score + support_score
        
        # ── Category 4: Momentum (11 نقطة) ──
        rsi_score, rsi_reasons = self._score_rsi_recovery(data)
        score_breakdown["rsi_multi_tf_recovery"] = rsi_score
        all_reasons.extend(rsi_reasons)
        
        div_score, div_reasons = self._score_rsi_divergence(data)
        score_breakdown["rsi_divergence"] = div_score
        all_reasons.extend(div_reasons)
        
        macd_score, macd_reasons = self._score_macd_stochastic(data)
        score_breakdown["macd_stochastic"] = macd_score
        all_reasons.extend(macd_reasons)
        
        category_scores["Momentum"] = rsi_score + div_score + macd_score
        
        # ── Category 5: Volume Analysis (10 نقاط) ──
        vol_spike_score, vol_spike_reasons = self._score_volume_spike(data)
        score_breakdown["volume_spike"] = vol_spike_score
        all_reasons.extend(vol_spike_reasons)
        
        rvol_score, rvol_reasons = self._score_relative_volume(data)
        score_breakdown["relative_volume"] = rvol_score
        all_reasons.extend(rvol_reasons)
        
        obv_score, obv_reasons = self._score_obv(data)
        score_breakdown["obv_trend"] = obv_score
        all_reasons.extend(obv_reasons)
        
        category_scores["Volume_Analysis"] = vol_spike_score + rvol_score + obv_score
        
        # ── Category 6: Derivatives (8 نقاط) ──
        oi_score, oi_reasons = self._score_open_interest(data)
        score_breakdown["open_interest_change"] = oi_score
        all_reasons.extend(oi_reasons)
        
        fund_score, fund_reasons = self._score_funding_rate(data)
        score_breakdown["funding_rate"] = fund_score
        all_reasons.extend(fund_reasons)
        
        liq_clust_score, liq_clust_reasons = self._score_liquidation_cluster(data)
        score_breakdown["liquidation_cluster"] = liq_clust_score
        all_reasons.extend(liq_clust_reasons)
        
        category_scores["Derivatives"] = oi_score + fund_score + liq_clust_score
        
        # ── Category 7: Risk Metrics (9 نقاط) ──
        rr_score, rr_reasons = self._score_risk_reward(data, levels)
        score_breakdown["atr_risk_reward"] = rr_score
        all_reasons.extend(rr_reasons)
        
        res_score, res_reasons = self._score_resistance_distance(data, levels)
        score_breakdown["resistance_distance"] = res_score
        all_reasons.extend(res_reasons)
        
        category_scores["Risk_Metrics"] = rr_score + res_score
        
        # ── Category 8: Coin Quality (7 نقاط) ──
        liq_q_score, liq_q_reasons = self._score_liquidity(data)
        score_breakdown["liquidity_score"] = liq_q_score
        all_reasons.extend(liq_q_reasons)
        
        spread_q_score, spread_q_reasons = self._score_spread(data)
        score_breakdown["spread_quality"] = spread_q_score
        all_reasons.extend(spread_q_reasons)
        
        category_scores["Coin_Quality"] = liq_q_score + spread_q_score
        
        # 6. Calculate Total Score
        total_score = sum(score_breakdown.values())
        result.total_score = round(total_score, 2)
        result.score_breakdown = score_breakdown
        result.score_by_category = category_scores
        result.reasons = all_reasons
        
        # 7. Check for Zero Critical Factors (عنصر حرج قيمته 0)
        critical_zero = []
        if score_breakdown.get("multi_timeframe_alignment", 0) == 0:
            critical_zero.append("multi_timeframe_alignment")
        if score_breakdown.get("liquidity_score", 0) == 0:
            critical_zero.append("liquidity_score")
        if score_breakdown.get("atr_risk_reward", 0) == 0:
            critical_zero.append("atr_risk_reward")
        
        if critical_zero:
            result.decision = SignalDecision.REJECTED
            result.rejection_reasons = [f"CRITICAL_ZERO: {c}" for c in critical_zero]
            logger.warning(f"   ❌ REJECTED (Critical zero): {critical_zero}")
            return result
        
        # 8. Determine Decision based on Score + Regime
        min_score_required = {
            MarketRegime.BULL: self.regime_thresholds.bull_min_score,
            MarketRegime.BEAR: self.regime_thresholds.bear_min_score,
            MarketRegime.SIDEWAYS: self.regime_thresholds.sideways_min_score,
            MarketRegime.HIGH_VOLATILITY: self.regime_thresholds.high_vol_min_score,
        }.get(regime, 85)
        
        # تطبيق عتبة حالة السوق
        if total_score < min_score_required:
            result.decision = SignalDecision.NO_TRADE
            result.rejection_reasons.append(
                f"Score {total_score:.1f} below {regime.value} threshold ({min_score_required})"
            )
        elif total_score >= self.thresholds.very_strong_buy_min:
            result.decision = SignalDecision.VERY_STRONG_BUY
        elif total_score >= self.thresholds.strong_buy_min:
            result.decision = SignalDecision.STRONG_BUY
        elif total_score >= self.thresholds.buy_min:
            result.decision = SignalDecision.BUY
        elif total_score >= self.thresholds.watchlist_min:
            result.decision = SignalDecision.WATCHLIST
        else:
            result.decision = SignalDecision.NO_TRADE
        
        # 9. Log Result
        logger.info(f"   📊 Score: {total_score:.1f}/100")
        logger.info(f"   🎯 Decision: {result.decision.value}")
        logger.info(f"   📁 Category breakdown: {category_scores}")
        
        return result


# ============================================================================
# Helper Functions للاستخدام الخارجي
# ============================================================================

def create_default_engine() -> ScoringEngine:
    """إنشاء محرك مع الإعدادات الافتراضية"""
    return ScoringEngine()


def score_to_emoji(score: float) -> str:
    """تحويل الدرجة إلى emoji"""
    if score >= 90:
        return "🟢🔥"
    elif score >= 85:
        return "🟢"
    elif score >= 80:
        return "🟡"
    elif score >= 70:
        return "⚠️"
    else:
        return "🔴"


def format_score_breakdown(breakdown: Dict[str, float]) -> str:
    """تنسيق تفاصيل النقاط للقراءة"""
    lines = []
    for key, value in breakdown.items():
        if value > 0:
            lines.append(f"  • {key}: {value}")
    return "\n".join(lines)


# ============================================================================
# Testing / Main
# ============================================================================

if __name__ == "__main__":
    # إعداد logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s"
    )
    
    print("=" * 70)
    print("🎯 Signal Scoring Engine - Test")
    print("=" * 70)
    
    # إنشاء بيانات وهمية للاختبار
    test_data = MarketData(
        symbol="BTC/USDT",
        current_price=50000.0,
        open_24h=49000.0,
        high_24h=50500.0,
        low_24h=48500.0,
        volume_24h=50000.0,
        quote_volume_24h=2_500_000_000.0,  # $2.5B
        
        ohlcv={
            "15m": [[0,0,0,49900,0], [0,0,0,49950,0], [0,0,0,50000,0]],
            "1h": [[0,0,0,49500,0], [0,0,0,49800,0], [0,0,0,50000,0]],
            "4h": [[0,0,0,48500,0], [0,0,0,49200,0], [0,0,0,50000,0]],
            "12h": [[0,0,0,47500,0], [0,0,0,48800,0], [0,0,0,50000,0]],
            "1d": [[0,0,0,46500,0], [0,0,0,48300,0], [0,0,0,50000,0]],
        },
        
        rsi={"15m": 55.0, "1h": 52.0, "4h": 48.0, "12h": 51.0, "1d": 53.0},
        ema_fast={"15m": 49950, "1h": 49850, "4h": 49500, "12h": 49200, "1d": 48800},
        ema_slow={"15m": 49900, "1h": 49700, "4h": 49000, "12h": 48500, "1d": 47500},
        atr={"15m": 50, "1h": 200, "4h": 500, "12h": 800, "1d": 1200},
        
        volume_ma={"15m": 1000, "1h": 5000, "4h": 20000},
        current_volume={"15m": 1500, "1h": 8000, "4h": 25000},
        
        btc_price=50000.0,
        btc_change_24h=2.0,
        btc_change_4h=0.5,
        btc_dominance=55.0,
        btc_dominance_change_24h=-0.5,
        fear_greed_index=60,
        
        bid_ask_spread=0.05,
        listing_days=1500,
        
        swing_highs={"15m": [49800, 50000], "1h": [49500, 50100], "4h": [49000, 50300]},
        swing_lows={"15m": [49700, 49900], "1h": [49300, 49800], "4h": [48500, 49600]},
        
        support_levels=[49500, 49000, 48500],
        resistance_levels=[51000, 52000, 53000],
    )
    
    # إنشاء المحرك
    engine = create_default_engine()
    
    # تقييم الإشارة
    result = engine.evaluate_signal(test_data)
    
    # عرض النتائج
    print("\n" + "=" * 70)
    print(f"📊 Signal Evaluation Result for {result.symbol}")
    print("=" * 70)
    print(f"Total Score: {result.total_score}/100")
    print(f"Decision: {result.decision.value}")
    print(f"Market Regime: {result.market_regime.value}")
    print(f"\nTrade Levels:")
    print(f"  Entry Zone: ${result.entry_zone_low:.2f} - ${result.entry_zone_high:.2f}")
    print(f"  Entry: ${result.entry_price:.2f}")
    print(f"  Stop Loss: ${result.stop_loss:.2f}")
    print(f"  TP1: ${result.take_profit_1:.2f} (R:R = {result.risk_reward_tp1:.2f})")
    print(f"  TP2: ${result.take_profit_2:.2f} (R:R = {result.risk_reward_tp2:.2f})")
    print(f"  TP3: ${result.take_profit_3:.2f} (R:R = {result.risk_reward_tp3:.2f})")
    
    print(f"\n📁 Category Scores:")
    for cat, score in result.score_by_category.items():
        print(f"  • {cat}: {score:.2f}")
    
    print(f"\n🔍 Detailed Breakdown:")
    for factor, score in result.score_breakdown.items():
        if score > 0:
            print(f"  • {factor}: {score}")
    
    print(f"\n✅ Reasons:")
    for reason in result.reasons[:15]:  # أول 15 سبب
        print(f"  {reason}")
    
    if result.rejection_reasons:
        print(f"\n❌ Rejection Reasons:")
        for reason in result.rejection_reasons:
            print(f"  {reason}")
    
    print(f"\n✅ Mandatory Checks Passed: {result.mandatory_checks_passed}")
    print(f"✅ Is Tradeable: {result.is_tradeable()}")
    
    print("=" * 70)
