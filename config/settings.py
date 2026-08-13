"""
==============================================================================
Crypto Signal Bot - Configuration Settings
==============================================================================
الإعدادات الرئيسية للاستراتيجية ونظام التقييم
يمكن تعديل هذه القيم دون تغيير منطق الكود الأساسي
==============================================================================
"""

from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional
from enum import Enum


class MarketRegime(str, Enum):
    """حالات السوق الرئيسية"""
    BULL = "BULL"
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"


class SignalDecision(str, Enum):
    """قرارات الإشارة"""
    VERY_STRONG_BUY = "VERY_STRONG_BUY"
    STRONG_BUY = "STRONG_BUY"
    BUY = "BUY"
    WATCHLIST = "WATCHLIST"
    NO_TRADE = "NO_TRADE"
    REJECTED = "REJECTED"


# ============================================================================
# أوزان نظام التقييم - المجموع = 100 نقطة
# ============================================================================

@dataclass
class ScoringWeights:
    """
    أوزان نظام التقييم - Signal Scoring Weights
    
    كل عنصر له وزن أقصى، ويتم منح نسبة منه حسب قوة الشرط.
    المجموع الكلي يجب أن يساوي 100 نقطة.
    """
    
    # ── 1. Market Regime (15 نقطة) ──────────────────────────────────────
    btc_trend_filter: float = 8.0          # حالة BTC على 4H و 1D
    btc_dominance_alignment: float = 4.0   # BTC.D وتوافقها مع Altcoins
    market_sentiment: float = 3.0           # Fear & Greed + VIX
    
    # ── 2. Trend Alignment (23 نقطة) ────────────────────────────────────
    multi_timeframe_alignment: float = 12.0  # محاذاة 15M/1H/4H/12H/1D
    ema_structure: float = 7.0             # علاقة EMA50/EMA200
    market_structure_hh_hl: float = 4.0    # Higher Highs / Higher Lows
    
    # ── 3. Structural Trigger (17 نقطة) ─────────────────────────────────
    liquidity_sweep: float = 6.0           # كنس السيولة
    break_of_structure: float = 6.0        # BOS صاعد
    support_demand_zone: float = 5.0       # منطقة دعم
    
    # ── 4. Momentum (11 نقطة) ───────────────────────────────────────────
    rsi_multi_tf_recovery: float = 5.0     # تعافي RSI متعدد الأطر
    rsi_divergence: float = 4.0            # انحراف إيجابي
    macd_stochastic: float = 2.0           # MACD/Stochastic RSI
    
    # ── 5. Volume Analysis (10 نقاط) ────────────────────────────────────
    volume_spike: float = 5.0              # ارتفاع مفاجئ في الحجم
    relative_volume: float = 3.0           # RVOL (Relative Volume)
    obv_trend: float = 2.0                 # On-Balance Volume
    
    # ── 6. Derivatives (8 نقاط) ─────────────────────────────────────────
    open_interest_change: float = 3.0      # تغير OI
    funding_rate: float = 3.0              # Funding Rate
    liquidation_cluster: float = 2.0       # مناطق التصفية
    
    # ── 7. Risk Metrics (9 نقاط) ────────────────────────────────────────
    atr_risk_reward: float = 5.0           # نسبة R:R بناءً على ATR
    resistance_distance: float = 4.0       # بُعد عن المقاومة
    
    # ── 8. Coin Quality (7 نقاط) ────────────────────────────────────────
    liquidity_score: float = 6.0           # حجم التداول والسيولة
    spread_quality: float = 1.0            # جودة الـ Spread
    
    def total(self) -> float:
        """حساب المجموع الكلي"""
        return sum(asdict(self).values())
    
    def validate(self) -> bool:
        """التحقق من صحة الأوزان (المجموع = 100)"""
        total = self.total()
        if abs(total - 100.0) > 0.01:
            raise ValueError(
                f"⚠️ الأوزان يجب أن تساوي 100، الحالي: {total}. "
                f"الفرق: {total - 100.0}"
            )
        return True
    
    def get_category_totals(self) -> Dict[str, float]:
        """إرجاع مجاميع كل فئة"""
        return {
            "Market_Regime": self.btc_trend_filter + self.btc_dominance_alignment + self.market_sentiment,
            "Trend_Alignment": self.multi_timeframe_alignment + self.ema_structure + self.market_structure_hh_hl,
            "Structural_Trigger": self.liquidity_sweep + self.break_of_structure + self.support_demand_zone,
            "Momentum": self.rsi_multi_tf_recovery + self.rsi_divergence + self.macd_stochastic,
            "Volume_Analysis": self.volume_spike + self.relative_volume + self.obv_trend,
            "Derivatives": self.open_interest_change + self.funding_rate + self.liquidation_cluster,
            "Risk_Metrics": self.atr_risk_reward + self.resistance_distance,
            "Coin_Quality": self.liquidity_score + self.spread_quality,
        }


# ============================================================================
# عتبات اتخاذ القرار - Signal Decision Thresholds
# ============================================================================

@dataclass
class SignalThresholds:
    """عتبات تصنيف قوة الإشارة"""
    
    # ── عتبات Score ──────────────────────────────────────────────────────
    very_strong_buy_min: int = 90   # 90-100: VERY STRONG BUY
    strong_buy_min: int = 85         # 85-89: STRONG BUY
    buy_min: int = 80                # 80-84: BUY (الحد الأدنى للإرسال)
    watchlist_min: int = 70          # 70-79: WATCHLIST
    # أقل من 70: NO TRADE
    
    # ── متطلبات Risk/Reward ─────────────────────────────────────────────
    min_rr_tp1: float = 1.5          # الحد الأدنى لـ TP1
    min_rr_tp2: float = 2.5          # الحد الأدنى لـ TP2
    min_rr_tp3: float = 3.5          # الحد الأدنى لـ TP3
    
    # ── متطلبات جودة العملة ──────────────────────────────────────────────
    min_volume_24h_usd: float = 2_000_000   # 2 مليون دولار حد أدنى
    max_spread_percent: float = 0.3          # 0.3% أقصى spread
    min_listing_days: int = 30               # 30 يوم منذ الإدراج
    max_24h_pump_percent: float = 40.0       # رفض Pump > 40%
    
    # ── معاملات ATR ──────────────────────────────────────────────────────
    atr_sl_multiplier: float = 1.5           # SL = Entry - (ATR × 1.5)
    atr_tp1_multiplier: float = 2.25         # TP1
    atr_tp2_multiplier: float = 3.75         # TP2
    atr_tp3_multiplier: float = 5.5          # TP3
    
    # ── Cooldown ─────────────────────────────────────────────────────────
    cooldown_hours: int = 12                 # 12 ساعة بعد كل إشارة
    cooldown_after_loss_hours: int = 24      # 24 ساعة بعد خسارة
    
    # ── متطلبات الحجم ───────────────────────────────────────────────────
    volume_spike_threshold: float = 1.5      # 1.5× المتوسط = spike عادي
    volume_strong_spike_threshold: float = 2.5  # 2.5× = spike قوي
    volume_ma_period: int = 20               # فترة حساب متوسط الحجم


# ============================================================================
# عتبات Market Regime
# ============================================================================

@dataclass
class MarketRegimeThresholds:
    """عتبات مختلفة حسب حالة السوق"""
    
    # ── BULL MARKET (متساهل نسبياً) ─────────────────────────────────────
    bull_min_score: int = 80
    bull_max_positions: int = 3
    
    # ── BEAR MARKET (متشدد جداً) ─────────────────────────────────────────
    bear_min_score: int = 92
    bear_max_positions: int = 1
    
    # ── SIDEWAYS (متوسط التشدد) ──────────────────────────────────────────
    sideways_min_score: int = 85
    sideways_max_positions: int = 2
    
    # ── HIGH VOLATILITY (تشدد شديد) ─────────────────────────────────────
    high_vol_min_score: int = 90
    high_vol_max_positions: int = 1


# ============================================================================
# إعدادات التداول العامة
# ============================================================================

@dataclass
class TradingConfig:
    """الإعدادات الرئيسية للتداول والتحليل"""
    
    # ── الأطر الزمنية ────────────────────────────────────────────────────
    timeframes: List[str] = field(
        default_factory=lambda: ["15m", "1h", "4h", "12h", "1d"]
    )
    primary_timeframe: str = "1h"
    
    # أوزان الأطر الزمنية (من الأعلى للأدنى)
    timeframe_weights: Dict[str, float] = field(default_factory=lambda: {
        "1d": 0.25,    # 25% - الاتجاه الكلي
        "12h": 0.20,   # 20% - تأكيد الاتجاه
        "4h": 0.25,    # 25% - الاتجاه الأساسي
        "1h": 0.20,    # 20% - توقيت الدخول
        "15m": 0.10,   # 10% - الزناد الدقيق
    })
    
    # ── EMA Settings ─────────────────────────────────────────────────────
    ema_fast: int = 50
    ema_slow: int = 200
    
    # ── RSI Settings ─────────────────────────────────────────────────────
    rsi_period: int = 14
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0
    rsi_strong_oversold: float = 20.0
    rsi_strong_overbought: float = 80.0
    
    # ── ATR Settings ─────────────────────────────────────────────────────
    atr_period: int = 14
    
    # ── MACD Settings ────────────────────────────────────────────────────
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    
    # ── BTC Filter Settings ──────────────────────────────────────────────
    btc_max_drop_4h_percent: float = 5.0       # رفض إذا نزل BTC > 5% خلال 4H
    btc_ema_loss_threshold_percent: float = 3.0 # رفض إذا فقد BTC EMA50 بـ > 3%
    btc_dominance_spike_percent: float = 2.0    # رفض إذا ارتفع BTC.D > 2% في 24H
    
    # ── Fear & Greed Thresholds ──────────────────────────────────────────
    fear_greed_extreme_fear: int = 15     # تحذير عند < 15
    fear_greed_extreme_greed: int = 85    # تحذير عند > 85
    
    # ── Market Structure Detection ───────────────────────────────────────
    swing_detection_lookback: int = 10    # عدد الشموع للنظر للخلف لاكتشاف Swing
    bos_confirmation_candles: int = 2     # عدد الشموع لتأكيد BOS


# ============================================================================
# إعدادات API والبيانات
# ============================================================================

@dataclass
class APIConfig:
    """إعدادات APIs"""
    
    # ── MEXC Public API ──────────────────────────────────────────────────
    mexc_base_url: str = "https://api.mexc.com"
    mexc_api_version: str = "api/v3"
    mexc_rate_limit: int = 12  # طلبات/ثانية
    
    # ── CoinGecko API (مجاني بدون Key) ───────────────────────────────────
    coingecko_base_url: str = "https://api.coingecko.com/api/v3"
    coingecko_rate_limit: int = 10  # طلبات/دقيقة (للخطة المجانية)
    
    # ── Alternative.me Fear & Greed ──────────────────────────────────────
    alternative_me_url: str = "https://api.alternative.me/fng/"
    
    # ── Coinalyze (بديل مجاني لـ CoinGlass) ──────────────────────────────
    coinalyze_base_url: str = "https://api.coinalyze.net/v1"
    
    # ── Timeout Settings ─────────────────────────────────────────────────
    request_timeout_seconds: int = 30
    max_retries: int = 3
    retry_delay_seconds: int = 5


# ============================================================================
# إعدادات Logging
# ============================================================================

@dataclass
class LoggingConfig:
    """إعدادات التسجيل"""
    
    log_level: str = "INFO"
    log_file_path: str = "logs/signal_bot.log"
    max_log_size_mb: int = 10
    backup_count: int = 5
    
    # الحقول المطلوب تسجيلها لكل تحليل
    required_log_fields: List[str] = field(default_factory=lambda: [
        "timestamp", "symbol", "price", "score", "decision",
        "rsi", "ema_fast", "ema_slow", "atr", "volume",
        "btc_status", "market_regime", "reasons", "rejection_reasons"
    ])


# ============================================================================
# إعدادات Telegram
# ============================================================================

@dataclass
class TelegramConfig:
    """إعدادات بوت Telegram"""
    
    message_max_length: int = 4096
    message_parse_mode: str = "HTML"  # أو "MarkdownV2"
    disable_web_page_preview: bool = True
    disable_notification: bool = False


# ============================================================================
# إعدادات Backtesting
# ============================================================================

@dataclass
class BacktestConfig:
    """إعدادات الـ Backtesting"""
    
    # العملات للاختبار
    default_symbols: List[str] = field(default_factory=lambda: [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
        "DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT"
    ])
    
    # الأطر الزمنية للاختبار
    backtest_timeframes: List[str] = field(
        default_factory=lambda: ["15m", "1h", "4h"]
    )
    
    # رأس المال الافتراضي
    initial_capital: float = 10_000.0
    position_size_percent: float = 2.0  # 2% لكل صفقة
    
    # الرسوم
    trading_fee_percent: float = 0.1  # 0.1% لكل صفقة


# ============================================================================
# إنشاء النسخ الافتراضية مع التحقق
# ============================================================================

def create_default_configs():
    """إنشاء جميع الإعدادات الافتراضية والتحقق من صحتها"""
    weights = ScoringWeights()
    weights.validate()  # سيتحقق من أن المجموع = 100
    
    return {
        "weights": weights,
        "thresholds": SignalThresholds(),
        "regime": MarketRegimeThresholds(),
        "trading": TradingConfig(),
        "api": APIConfig(),
        "logging": LoggingConfig(),
        "telegram": TelegramConfig(),
        "backtest": BacktestConfig(),
    }


# التصدير للاستخدام العام
DEFAULT_WEIGHTS = ScoringWeights()
DEFAULT_WEIGHTS.validate()

DEFAULT_THRESHOLDS = SignalThresholds()
DEFAULT_REGIME = MarketRegimeThresholds()
DEFAULT_TRADING = TradingConfig()
DEFAULT_API = APIConfig()


# ============================================================================
# Helper Functions
# ============================================================================

def get_mandatory_conditions() -> List[str]:
    """
    إرجاع قائمة بالشروط الإلزامية للإشارة.
    فشل أي شرط = NO TRADE فوري حتى مع Score مرتفع.
    """
    return [
        "BTC_NOT_CRASHING",           # BTC لا ينهار بقوة
        "MULTI_TF_CONSISTENT",        # الأطر الزمنية متسقة
        "VOLUME_CONFIRMATION",        # تأكيد الحجم
        "VALID_RISK_REWARD",          # R:R مناسب
        "NO_STRONG_RESISTANCE",       # لا مقاومة قوية قريبة
        "ADEQUATE_LIQUIDITY",         # سيولة كافية
        "COOLDOWN_RESPECTED",         # احترام Cooldown
        "NO_PUMP_DETECTED",           # لا Pump مفاجئ
        "MARKET_REGIME_OK",           # حالة السوق مناسبة
        "ALL_SCORE_COMPONENTS_POSITIVE",  # لا عنصر بقيمة 0
    ]


# ============================================================================
# نقطة الدخول الرئيسية عند تشغيل الإعدادات
# ============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("🔧 Crypto Signal Bot - Configuration Validation")
    print("=" * 70)
    
    configs = create_default_configs()
    
    print("\n📊 Scoring Weights Summary:")
    print(f"   Total: {configs['weights'].total()}/100 ✅")
    
    print("\n📋 Category Breakdown:")
    for category, total in configs['weights'].get_category_totals().items():
        print(f"   • {category}: {total} points")
    
    print("\n🎯 Signal Thresholds:")
    print(f"   • VERY STRONG BUY: ≥ {configs['thresholds'].very_strong_buy_min}")
    print(f"   • STRONG BUY: ≥ {configs['thresholds'].strong_buy_min}")
    print(f"   • BUY: ≥ {configs['thresholds'].buy_min}")
    print(f"   • WATCHLIST: ≥ {configs['thresholds'].watchlist_min}")
    print(f"   • NO TRADE: < {configs['thresholds'].watchlist_min}")
    
    print("\n✅ All configurations validated successfully!")
    print("=" * 70)

# ═══════════════════════════════════════════════════════════════════════════
# Multi-Timeframe Configuration
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class MTFConfig:
    """إعدادات التحليل متعدد الأطر"""
    
    # الأطر الزمنية بالترتيب من الأعلى للأدنى
    timeframes: List[str] = field(
        default_factory=lambda: ["1d", "12h", "4h", "1h", "15m"]
    )
    
    # أوزان الأطر الزمنية (مجموعها = 1.0)
    timeframe_weights: Dict[str, float] = field(default_factory=lambda: {
        "1d": 0.25,    # 25% - الاتجاه الكلي
        "12h": 0.20,   # 20% - تأكيد الاتجاه
        "4h": 0.25,    # 25% - الاتجاه الأساسي
        "1h": 0.20,    # 20% - توقيت الدخول
        "15m": 0.10,   # 10% - الزناد الدقيق
    })
    
    # الحد الأدنى لعدد الشموع
    min_candles_required: int = 200
    
    # عتبات درجة المحاذاة
    perfect_alignment_threshold: int = 85
    strong_alignment_threshold: int = 70
    partial_alignment_threshold: int = 50
    conflicting_threshold: int = 30
    
    # عقوبات التعارضات
    critical_conflict_penalty: float = 100.0
    major_conflict_penalty: float = 40.0
    moderate_conflict_penalty: float = 25.0
    minor_conflict_penalty: float = 10.0


# إضافة إلى create_default_configs
def create_default_configs():
    """إنشاء جميع الإعدادات الافتراضية والتحقق من صحتها"""
    weights = ScoringWeights()
    weights.validate()
    
    return {
        "weights": weights,
        "thresholds": SignalThresholds(),
        "regime": MarketRegimeThresholds(),
        "trading": TradingConfig(),
        "api": APIConfig(),
        "logging": LoggingConfig(),
        "telegram": TelegramConfig(),
        "backtest": BacktestConfig(),
        "mtf": MTFConfig(),  # [جديد]
    }


# التصدير
DEFAULT_MTF = MTFConfig()
