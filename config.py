"""
==============================================================================
Crypto Signal Bot - Global Configuration Wrapper
==============================================================================
هذا الملف يوفر وصولاً سهلاً للإعدادات من أي مكان في المشروع

الاستخدام:
    from config import settings, weights, thresholds
    print(settings.trading.ema_fast)
==============================================================================
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# تحميل المتغيرات البيئية
load_dotenv()

# استيراد الإعدادات من المجلد config/
from config.settings import (
    # الإعدادات الرئيسية
    ScoringWeights,
    SignalThresholds,
    MarketRegimeThresholds,
    TradingConfig,
    APIConfig,
    LoggingConfig,
    TelegramConfig,
    BacktestConfig,
    
    # Enums
    MarketRegime,
    SignalDecision,
    
    # النسخ الافتراضية
    DEFAULT_WEIGHTS,
    DEFAULT_THRESHOLDS,
    DEFAULT_REGIME,
    DEFAULT_TRADING,
    DEFAULT_API,
)

# ═══════════════════════════════════════════════════════════════════════════
# إعدادات عامة (من البيئة)
# ═══════════════════════════════════════════════════════════════════════════

class GlobalConfig:
    """إعدادات عامة من المتغيرات البيئية"""
    
    # Bot Mode
    BOT_MODE = os.getenv("BOT_MODE", "PAPER_TRADING")  # PAPER_TRADING, LIVE, BACKTEST
    ENVIRONMENT = os.getenv("ENVIRONMENT", "DEVELOPMENT")  # DEVELOPMENT, PRODUCTION, TESTING
    
    # Telegram
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
    TELEGRAM_LOG_CHAT_ID = os.getenv("TELEGRAM_LOG_CHAT_ID")
    
    # APIs
    MEXC_API_KEY = os.getenv("MEXC_API_KEY")
    MEXC_API_SECRET = os.getenv("MEXC_API_SECRET")
    COINGLASS_API_KEY = os.getenv("COINGLASS_API_KEY")
    COINMARKETCAP_API_KEY = os.getenv("COINMARKETCAP_API_KEY")
    COINGECKO_API_KEY = os.getenv("COINGECKO_API_KEY")
    
    # Webhook Security
    WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")
    
    # Paths
    BASE_DIR = Path(__file__).parent
    LOGS_DIR = BASE_DIR / "logs"
    DATA_DIR = BASE_DIR / "data"
    CACHE_DIR = BASE_DIR / "cache"
    
    @classmethod
    def validate(cls):
        """التحقق من صحة الإعدادات الحساسة"""
        warnings = []
        
        if not cls.TELEGRAM_BOT_TOKEN:
            warnings.append("⚠️ TELEGRAM_BOT_TOKEN not set")
        
        if not cls.TELEGRAM_CHAT_ID:
            warnings.append("⚠️ TELEGRAM_CHAT_ID not set")
        
        if cls.ENVIRONMENT == "PRODUCTION" and not cls.WEBHOOK_SECRET:
            warnings.append("⚠️ WEBHOOK_SECRET not set in production")
        
        return warnings
    
    @classmethod
    def info(cls):
        """عرض معلومات الإعدادات"""
        print("=" * 70)
        print("🌐 Global Configuration")
        print("=" * 70)
        print(f"   Environment: {cls.ENVIRONMENT}")
        print(f"   Bot Mode: {cls.BOT_MODE}")
        print(f"   Telegram Token: {'✅ Set' if cls.TELEGRAM_BOT_TOKEN else '❌ Not set'}")
        print(f"   Telegram Chat: {'✅ Set' if cls.TELEGRAM_CHAT_ID else '❌ Not set'}")
        print(f"   MEXC API Key: {'✅ Set' if cls.MEXC_API_KEY else '⚠️ Not set (Public only)'}")
        print(f"   CoinGlass Key: {'✅ Set' if cls.COINGLASS_API_KEY else '⚠️ Not set (Using free alternative)'}")
        
        warnings = cls.validate()
        if warnings:
            print(f"\n⚠️ Warnings:")
            for w in warnings:
                print(f"   {w}")
        
        print("=" * 70)


# تصدير سهل الاستخدام
settings = GlobalConfig
weights = DEFAULT_WEIGHTS
thresholds = DEFAULT_THRESHOLDS
regime = DEFAULT_REGIME
trading = DEFAULT_TRADING
api = DEFAULT_API


if __name__ == "__main__":
    GlobalConfig.info()
