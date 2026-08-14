"""
==============================================================================
Crypto Signal Bot - Configuration Settings
==============================================================================
الإعدادات الرئيسية للاستراتيجية ونظام التقييم
يمكن تعديل هذه القيم دون تغيير منطق الكود الأساسي

آخر تحديث: المرحلة الرابعة (Data Layer) + Native Timeframes (1W بدلاً من 12h)
==============================================================================
"""

from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional
from enum import Enum


# ═══════════════════════════════════════════════════════════════════════════
# Enums
# ═══════════════════════════════════════════════════════════════════════════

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


class BotMode(str, Enum):
    """أوضاع تشغيل البوت"""
    PAPER_TRADING = "PAPER_TRADING"
    LIVE = "LIVE"
    BACKTEST = "BACKTEST"


class Environment(str, Enum):
    """بيئات التشغيل"""
    DEVELOPMENT = "DEVELOPMENT"
    TESTING = "TESTING"
    PRODUCTION = "PRODUCTION"


# ═══════════════════════════════════════════════════════════════════════════
# أوزان نظام التقييم - المجموع = 100 نقطة
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ScoringWeights:
    """
    أوزان نظام التقييم - Signal Scoring Weights
    
    كل عنصر له وزن أقصى، ويتم منح نسبة منه حسب قوة الشرط.
    المجموع الكلي يجب أن يساوي 100 نقطة.
    """
    
    # ── 1. Market Regime (15 نقطة) ──────────────────────────────────────
    btc_trend_filter: float = 8.0
    btc_dominance_alignment: float = 4.0
    market_sentiment: float = 3.0
    
    # ── 2. Trend Alignment (23 نقطة) ────────────────────────────────────
    multi_timeframe_alignment: float = 12.0
    ema_structure: float = 7.0
    market_structure_hh_hl: float = 4.0
    
    # ── 3. Structural Trigger (17 نقطة) ─────────────────────────────────
    liquidity_sweep: float = 6.0
    break_of_structure: float = 6.0
    support_demand_zone: float = 5.0
    
    # ── 4. Momentum (11 نقطة) ───────────────────────────────────────────
    rsi_multi_tf_recovery: float = 5.0
    rsi_divergence: float = 4.0
    macd_stochastic: float = 2.0
    
    # ── 5. Volume Analysis (10 نقاط) ────────────────────────────────────
    volume_spike: float = 5.0
    relative_volume: float = 3.0
    obv_trend: float = 2.0
    
    # ── 6. Derivatives (8 نقاط) ─────────────────────────────────────────
    open_interest_change: float = 3.0
    funding_rate: float = 3.0
    liquidation_cluster: float = 2.0
    
    # ── 7. Risk Metrics (9 نقاط) ────────────────────────────────────────
    atr_risk_reward: float = 5.0
    resistance_distance: float = 4.0
    
    # ── 8. Coin Quality (7 نقاط) ────────────────────────────────────────
    liquidity_score: float = 6.0
    spread_quality: float = 1.0
    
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


# ═══════════════════════════════════════════════════════════════════════════
# عتبات اتخاذ القرار - Signal Decision Thresholds
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class SignalThresholds:
    """عتبات تصنيف قوة الإشارة"""
    
    # ── عتبات Score ──────────────────────────────────────────────────────
    very_strong_buy_min: int = 90
    strong_buy_min: int = 85
    buy_min: int = 80
    watchlist_min: int = 70
    
    # ── متطلبات Risk/Reward ─────────────────────────────────────────────
    min_rr_tp1: float = 1.5
    min_rr_tp2: float = 2.5
    min_rr_tp3: float = 3.5
    
    # ── متطلبات جودة العملة ──────────────────────────────────────────────
    min_volume_24h_usd: float = 2_000_000
    max_spread_percent: float = 0.3
    min_listing_days: int = 30
    max_24h_pump_percent: float = 40.0
    
    # ── معاملات ATR ──────────────────────────────────────────────────────
    atr_sl_multiplier: float = 1.5
    atr_tp1_multiplier: float = 2.25
    atr_tp2_multiplier: float = 3.75
    atr_tp3_multiplier: float = 5.5
    
    # ── Cooldown ─────────────────────────────────────────────────────────
    cooldown_hours: int = 12
    cooldown_after_loss_hours: int = 24
    
    # ── متطلبات الحجم ───────────────────────────────────────────────────
    volume_spike_threshold: float = 1.5
    volume_strong_spike_threshold: float = 2.5
    volume_ma_period: int = 20


# ═══════════════════════════════════════════════════════════════════════════
# عتبات Market Regime
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class MarketRegimeThresholds:
    """عتبات مختلفة حسب حالة السوق"""
    
    # BULL MARKET
    bull_min_score: int = 80
    bull_max_positions: int = 3
    
    # BEAR MARKET (متشدد جداً)
    bear_min_score: int = 92
    bear_max_positions: int = 1
    
    # SIDEWAYS
    sideways_min_score: int = 85
    sideways_max_positions: int = 2
    
    # HIGH VOLATILITY
    high_vol_min_score: int = 90
    high_vol_max_positions: int = 1


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات التداول العامة
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class TradingConfig:
    """الإعدادات الرئيسية للتداول والتحليل"""
    
    # ── الأطر الزمنية (أطر أصلية على MEXC) ─────────────────────────────
    # تم تغيير 12h إلى 1W لأن MEXC لا يوفر 12h مباشرة
    timeframes: List[str] = field(
        default_factory=lambda: ["15m", "1h", "4h", "1d", "1W"]
    )
    primary_timeframe: str = "1h"
    
    # أوزان الأطر الزمنية (مجموعها = 1.0)
    timeframe_weights: Dict[str, float] = field(default_factory=lambda: {
        "1W": 0.20,   # 20% - الاتجاه الكلي (Macro)
        "1d": 0.25,   # 25% - الاتجاه الرئيسي
        "4h": 0.25,   # 25% - الاتجاه الأساسي
        "1h": 0.20,   # 20% - توقيت الدخول
        "15m": 0.10,  # 10% - الزناد الدقيق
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
    
    # ── Stochastic RSI Settings ──────────────────────────────────────────
    stoch_rsi_period: int = 14
    stoch_rsi_smooth_k: int = 3
    stoch_rsi_smooth_d: int = 3
    
    # ── Volume Settings ──────────────────────────────────────────────────
    volume_ma_period: int = 20
    volume_spike_threshold: float = 1.5
    volume_strong_spike_threshold: float = 2.5
    
    # ── BTC Filter Settings ──────────────────────────────────────────────
    btc_max_drop_4h_percent: float = 5.0
    btc_ema_loss_threshold_percent: float = 3.0
    btc_dominance_spike_percent: float = 2.0
    
    # ── Fear & Greed Thresholds ──────────────────────────────────────────
    fear_greed_extreme_fear: int = 15
    fear_greed_extreme_greed: int = 85
    
    # ── Market Structure Detection ───────────────────────────────────────
    swing_detection_lookback: int = 10
    bos_confirmation_candles: int = 2
    
    # ── Swing Point Detection ────────────────────────────────────────────
    swing_left_bars: int = 5
    swing_right_bars: int = 5


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات API والبيانات
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class APIConfig:
    """إعدادات APIs"""
    
    # ── MEXC Public API ──────────────────────────────────────────────────
    mexc_base_url: str = "https://api.mexc.com"
    mexc_api_version: str = "api/v3"
    mexc_rate_limit: int = 12          # طلبات/ثانية
    mexc_max_klines: int = 1000        # أقصى عدد شموع لكل طلب
    
    # ── CoinGecko API (مجاني بدون Key) ───────────────────────────────────
    coingecko_base_url: str = "https://api.coingecko.com/api/v3"
    coingecko_rate_limit: int = 10     # طلبات/دقيقة
    
    # ── Alternative.me Fear & Greed ──────────────────────────────────────
    alternative_me_url: str = "https://api.alternative.me/fng/"
    
    # ── Coinalyze (بديل مجاني لـ CoinGlass) ──────────────────────────────
    coinalyze_base_url: str = "https://api.coinalyze.net/v1"
    coinalyze_rate_limit: int = 10     # طلبات/ثانية
    
    # ── Timeout Settings ─────────────────────────────────────────────────
    request_timeout_seconds: int = 30
    max_retries: int = 3
    retry_delay_seconds: int = 2       # Exponential backoff base
    
    # ── Cache Settings ───────────────────────────────────────────────────
    cache_enabled: bool = True
    cache_max_size: int = 500
    cache_default_ttl: float = 60.0    # ثواني
    
    # ── Rate Limit Settings ──────────────────────────────────────────────
    rate_limit_enabled: bool = True
    
    # ── Validation Settings ──────────────────────────────────────────────
    validate_data: bool = True
    min_candles_required: int = 200
    max_price_change_percent: float = 50.0
    
    # ── Fallback Settings ────────────────────────────────────────────────
    use_fallback_on_failure: bool = True
    fallback_to_no_trade: bool = True  # إذا فشل مصدر أساسي → NO TRADE


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Cache TTL
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class CacheTTLConfig:
    """أوقات الصلاحية لكل نوع بيانات (بالثواني)"""
    
    # Klines (تعتمد على الإطار الزمني)
    # تم تغيير klines_12h إلى klines_1w
    klines_15m: float = 60.0          # 1 دقيقة
    klines_1h: float = 120.0          # 2 دقيقة
    klines_4h: float = 300.0          # 5 دقائق
    klines_1d: float = 900.0          # 15 دقيقة
    klines_1w: float = 3600.0         # ساعة واحدة
    
    # Ticker
    ticker_24h: float = 30.0          # 30 ثانية
    
    # Exchange Info
    exchange_info: float = 3600.0     # 1 ساعة
    
    # Market Data
    fear_greed: float = 3600.0        # 1 ساعة
    btc_dominance: float = 300.0      # 5 دقائق
    
    # Order Book
    order_book: float = 10.0          # 10 ثواني
    
    # Derivatives
    open_interest: float = 300.0      # 5 دقائق
    funding_rate: float = 300.0       # 5 دقائق


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Multi-Timeframe
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class MTFConfig:
    """إعدادات التحليل متعدد الأطر"""
    
    # الأطر الزمنية بالترتيب من الأعلى للأدنى (أطر أصلية على MEXC)
    timeframes: List[str] = field(
        default_factory=lambda: ["1W", "1d", "4h", "1h", "15m"]
    )
    
    # أوزان الأطر الزمنية (مجموعها = 1.0)
    timeframe_weights: Dict[str, float] = field(default_factory=lambda: {
        "1W": 0.20,   # 20% - الاتجاه الكلي (Macro)
        "1d": 0.25,   # 25% - الاتجاه الرئيسي
        "4h": 0.25,   # 25% - الاتجاه الأساسي
        "1h": 0.20,   # 20% - توقيت الدخول
        "15m": 0.10,  # 10% - الزناد الدقيق
    })
    
    # الحد الأدنى لعدد الشموع
    # ملاحظة: 1W يحتاج عدد أقل من الشموع (100 شمعة أسبوعية = سنتين)
    min_candles_per_timeframe: Dict[str, int] = field(default_factory=lambda: {
        "1W": 100,
        "1d": 200,
        "4h": 200,
        "1h": 200,
        "15m": 200,
    })
    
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


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Logging
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class LoggingConfig:
    """إعدادات التسجيل"""
    
    log_level: str = "INFO"
    log_file_path: str = "logs/signal_bot.log"
    max_log_size_mb: int = 10
    backup_count: int = 5
    log_to_console: bool = True
    log_to_file: bool = True
    
    # الحقول المطلوب تسجيلها لكل تحليل
    required_log_fields: List[str] = field(default_factory=lambda: [
        "timestamp", "symbol", "price", "score", "decision",
        "rsi", "ema_fast", "ema_slow", "atr", "volume",
        "btc_status", "market_regime", "reasons", "rejection_reasons"
    ])


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Telegram
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class TelegramConfig:
    """إعدادات بوت Telegram"""
    
    message_max_length: int = 4096
    message_parse_mode: str = "HTML"
    disable_web_page_preview: bool = True
    disable_notification: bool = False
    
    # Rate Limiting للرسائل
    max_messages_per_minute: int = 20
    
    # تنسيق الرسائل
    include_chart_link: bool = False  # يمكن إضافته لاحقاً
    include_reasons: bool = True
    include_score_breakdown: bool = False


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Backtesting
# ═══════════════════════════════════════════════════════════════════════════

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
    position_size_percent: float = 2.0
    
    # الرسوم
    trading_fee_percent: float = 0.1
    
    # Slippage
    slippage_percent: float = 0.05
    
    # فترة الاختبار
    default_lookback_days: int = 90


# ═══════════════════════════════════════════════════════════════════════════
# إعدادات Coin Filter
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class CoinFilterConfig:
    """إعدادات تصفية العملات"""
    
    # متطلبات السيولة
    min_volume_24h_usd: float = 2_000_000
    min_quote_volume_24h: float = 1_000_000
    
    # متطلبات الجودة
    max_spread_percent: float = 0.3
    min_listing_days: int = 30
    
    # استبعاد Pump
    max_24h_change_percent: float = 40.0
    max_volume_spike_ratio: float = 10.0
    
    # استبعاد العملات غير المستقرة
    exclude_stablecoins: bool = True
    exclude_wrapped_tokens: bool = True
    
    # قائمة الاستبعاد الثابتة
    excluded_symbols: List[str] = field(default_factory=lambda: [
        "USDC/USDT", "BUSD/USDT", "TUSD/USDT", "DAI/USDT",
        "WBTC/USDT", "WETH/USDT",
    ])
    
    # قائمة الأولوية (العملات الرئيسية)
    priority_symbols: List[str] = field(default_factory=lambda: [
        "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT",
        "XRP/USDT", "ADA/USDT", "DOGE/USDT", "AVAX/USDT",
        "DOT/USDT", "LINK/USDT", "MATIC/USDT", "LTC/USDT",
    ])


# ═══════════════════════════════════════════════════════════════════════════
# إنشاء النسخ الافتراضية مع التحقق
# ═══════════════════════════════════════════════════════════════════════════

def create_default_configs() -> Dict:
    """إنشاء جميع الإعدادات الافتراضية والتحقق من صحتها"""
    weights = ScoringWeights()
    weights.validate()  # سيتحقق من أن المجموع = 100
    
    return {
        "weights": weights,
        "thresholds": SignalThresholds(),
        "regime": MarketRegimeThresholds(),
        "trading": TradingConfig(),
        "api": APIConfig(),
        "cache_ttl": CacheTTLConfig(),
        "mtf": MTFConfig(),
        "logging": LoggingConfig(),
        "telegram": TelegramConfig(),
        "backtest": BacktestConfig(),
        "coin_filter": CoinFilterConfig(),
    }


# التصدير للاستخدام العام
DEFAULT_WEIGHTS = ScoringWeights()
DEFAULT_WEIGHTS.validate()

DEFAULT_THRESHOLDS = SignalThresholds()
DEFAULT_REGIME = MarketRegimeThresholds()
DEFAULT_TRADING = TradingConfig()
DEFAULT_API = APIConfig()
DEFAULT_CACHE_TTL = CacheTTLConfig()
DEFAULT_MTF = MTFConfig()
DEFAULT_LOGGING = LoggingConfig()
DEFAULT_TELEGRAM = TelegramConfig()
DEFAULT_BACKTEST = BacktestConfig()
DEFAULT_COIN_FILTER = CoinFilterConfig()


# ═══════════════════════════════════════════════════════════════════════════
# Helper Functions
# ═══════════════════════════════════════════════════════════════════════════

def get_mandatory_conditions() -> List[str]:
    """
    إرجاع قائمة بالشروط الإلزامية للإشارة.
    فشل أي شرط = NO TRADE فوري حتى مع Score مرتفع.
    """
    return [
        "BTC_NOT_CRASHING",
        "MULTI_TF_CONSISTENT",
        "VOLUME_CONFIRMATION",
        "VALID_RISK_REWARD",
        "NO_STRONG_RESISTANCE",
        "ADEQUATE_LIQUIDITY",
        "COOLDOWN_RESPECTED",
        "NO_PUMP_DETECTED",
        "MARKET_REGIME_OK",
        "ALL_SCORE_COMPONENTS_POSITIVE",
    ]


def get_mexc_interval_map() -> Dict[str, str]:
    """
    تحويل الأطر الزمنية المطلوبة إلى صيغة MEXC
    
    ملاحظة: 
    - 1W هو إطار أصلي على MEXC (لا يحتاج تحويل)
    - تم إزالة 12h لأننا نستخدم أطر أصلية فقط
    """
    return {
        "15m": "15m",
        "1h": "60m",      # MEXC يستخدم "60m" بدلاً من "1h"
        "4h": "4h",
        "1d": "1d",
        "1W": "1W",       # إطار أسبوعي أصلي على MEXC
    }


def get_available_mexc_intervals() -> List[str]:
    """الأطر الزمنية المتاحة على MEXC"""
    return ["1m", "5m", "15m", "30m", "60m", "4h", "1d", "1W", "1M"]


def get_timeframes_in_order() -> List[str]:
    """إرجاع الأطر الزمنية بالترتيب من الأعلى للأدنى"""
    return ["1W", "1d", "4h", "1h", "15m"]


# ═══════════════════════════════════════════════════════════════════════════
# نقطة الدخول الرئيسية عند تشغيل الإعدادات
# ═══════════════════════════════════════════════════════════════════════════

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
    
    print("\n⏱️ Timeframes (Native - MEXC Supported):")
    print(f"   • Order: {configs['trading'].timeframes}")
    print(f"   • Primary: {configs['trading'].primary_timeframe}")
    print(f"   • Weights:")
    for tf, weight in configs['trading'].timeframe_weights.items():
        print(f"     - {tf}: {weight*100:.0f}%")
    
    print("\n🌐 API Configuration:")
    print(f"   • MEXC Base URL: {configs['api'].mexc_base_url}")
    print(f"   • MEXC Rate Limit: {configs['api'].mexc_rate_limit} req/s")
    print(f"   • Request Timeout: {configs['api'].request_timeout_seconds}s")
    print(f"   • Max Retries: {configs['api'].max_retries}")
    print(f"   • Cache Enabled: {configs['api'].cache_enabled}")
    
    print("\n⏱️ Cache TTL Settings:")
    print(f"   • Klines 15m: {configs['cache_ttl'].klines_15m}s")
    print(f"   • Klines 1H: {configs['cache_ttl'].klines_1h}s")
    print(f"   • Klines 4H: {configs['cache_ttl'].klines_4h}s")
    print(f"   • Klines 1D: {configs['cache_ttl'].klines_1d}s")
    print(f"   • Klines 1W: {configs['cache_ttl'].klines_1w}s")
    print(f"   • Ticker 24h: {configs['cache_ttl'].ticker_24h}s")
    print(f"   • Fear & Greed: {configs['cache_ttl'].fear_greed}s")
    
    print("\n🔍 Coin Filter Settings:")
    print(f"   • Min Volume: ${configs['coin_filter'].min_volume_24h_usd:,.0f}")
    print(f"   • Max Spread: {configs['coin_filter'].max_spread_percent}%")
    print(f"   • Min Listing Days: {configs['coin_filter'].min_listing_days}")
    print(f"   • Priority Symbols: {len(configs['coin_filter'].priority_symbols)}")
    
    print("\n🏛️ Market Regimes Supported:")
    for regime in MarketRegime:
        print(f"   • {regime.value}")
    
    print("\n🔄 MEXC Interval Map:")
    for our_tf, mexc_tf in get_mexc_interval_map().items():
        print(f"   • {our_tf} → {mexc_tf}")
    
    print("\n✅ All configurations validated successfully!")
    print("=" * 70)
