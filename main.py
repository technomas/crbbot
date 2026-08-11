#!/usr/bin/env python3
"""
==============================================================================
Crypto Signal Bot - Main Entry Point
==============================================================================
نقطة الدخول الرئيسية للبوت

الاستخدام:
    # التشغيل العادي (مراقبة السوق)
    python main.py
    
    # وضع الاختبار
    python main.py --test
    
    # Backtesting
    python main.py --backtest
    
    # Paper Trading
    python main.py --paper
    
    # عرض الإعدادات فقط
    python main.py --show-config
==============================================================================
"""

import os
import sys
import argparse
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional

# إضافة المجلد الحالي إلى المسار
sys.path.insert(0, str(Path(__file__).parent))

try:
    from dotenv import load_dotenv
    from loguru import logger
except ImportError:
    print("❌ المكتبات الأساسية غير مثبتة!")
    print("   يرجى تشغيل: pip install -r requirements.txt")
    sys.exit(1)


# ═══════════════════════════════════════════════════════════════════════════
# تهيئة البيئة والمتغيرات
# ═══════════════════════════════════════════════════════════════════════════

def setup_environment():
    """تهيئة المتغيرات البيئية والمسارات"""
    # تحميل ملف .env
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        print("⚠️ ملف .env غير موجود، سيتم استخدام القيم الافتراضية")
    
    # إنشاء مجلدات أساسية
    essential_dirs = ["logs", "data", "backtest_results", "cache"]
    for dir_name in essential_dirs:
        dir_path = Path(__file__).parent / dir_name
        dir_path.mkdir(exist_ok=True)


def setup_logging(level: str = "INFO", log_to_file: bool = True) -> None:
    """إعداد نظام Logging باستخدام loguru"""
    # إزالة الـ handler الافتراضي
    logger.remove()
    
    # تنسيق الـ logs
    log_format = (
        "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
        "<level>{message}</level>"
    )
    
    # Console logging
    logger.add(
        sys.stderr,
        format=log_format,
        level=level,
        colorize=True,
        backtrace=True,
        diagnose=True,
    )
    
    # File logging
    if log_to_file:
        log_file = os.getenv("LOG_FILE_PATH", "logs/signal_bot.log")
        logger.add(
            log_file,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
            level=level,
            rotation="10 MB",       # تدوير الملف عند 10MB
            retention="30 days",    # الاحتفاظ بالسجلات لمدة 30 يوم
            compression="zip",      # ضغط السجلات القديمة
            encoding="utf-8",
        )
    
    logger.info(f"✅ Logging initialized - Level: {level}")


# ═══════════════════════════════════════════════════════════════════════════
# وضع التشغيل الرئيسي - Main Modes
# ═══════════════════════════════════════════════════════════════════════════

def run_monitor_mode():
    """
    وضع المراقبة: فحص السوق وإرسال الإشارات
    (سيتم تفعيله بالكامل في المراحل القادمة)
    """
    logger.info("🚀 Starting Crypto Signal Bot in Monitor Mode")
    
    try:
        # استيراد الوحدات الأساسية
        from config.settings import (
            DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS, DEFAULT_TRADING
        )
        from strategy.scoring import create_default_engine
        
        # التحقق من الإعدادات
        DEFAULT_WEIGHTS.validate()
        logger.info(f"✅ Configuration validated - Total weights: {DEFAULT_WEIGHTS.total()}/100")
        
        # إنشاء محرك التقييم
        engine = create_default_engine()
        logger.info("✅ Scoring engine initialized")
        
        # عرض معلومات أساسية
        logger.info(f"📊 Signal Thresholds:")
        logger.info(f"   • BUY threshold: {DEFAULT_THRESHOLDS.buy_min}+")
        logger.info(f"   • Min R:R TP1: {DEFAULT_THRESHOLDS.min_rr_tp1}")
        logger.info(f"   • Min Volume: ${DEFAULT_THRESHOLDS.min_volume_24h_usd:,.0f}")
        
        # ════════════════════════════════════════════════════════════════
        # ملاحظة: منطق مراقبة السوق الفعلي سيتم في المرحلة 5-7
        # بعد ربط MEXC API وبناء Data Layer
        # ════════════════════════════════════════════════════════════════
        
        logger.info("⏳ Market monitoring logic will be implemented in Phase 5-7")
        logger.info("💡 Current phase: Infrastructure setup (Phase 2 completed)")
        
        # محاكاة تشغيل بسيط للتأكد
        logger.info("🔍 Testing engine with mock data...")
        
        from strategy.scoring import MarketData
        
        mock_data = MarketData(
            symbol="BTC/USDT",
            current_price=65000.0,
            open_24h=64500.0,
            high_24h=65500.0,
            low_24h=64200.0,
            volume_24h=25000.0,
            quote_volume_24h=1_600_000_000.0,
            btc_price=65000.0,
            btc_change_24h=0.8,
            btc_change_4h=0.3,
            fear_greed_index=58,
        )
        
        result = engine.evaluate_signal(mock_data)
        logger.info(f"📊 Test result - Score: {result.total_score}/100, Decision: {result.decision.value}")
        
        logger.success("✅ System test completed successfully!")
        
    except Exception as e:
        logger.exception(f"❌ Error in monitor mode: {e}")
        raise


def run_backtest_mode():
    """وضع الـ Backtesting (سيتم تفعيله في المرحلة 9)"""
    logger.info("📈 Backtest Mode - Will be implemented in Phase 9")
    logger.info("💡 This mode will test the strategy against historical data")
    pass


def run_paper_mode():
    """وضع الـ Paper Trading (سيتم تفعيله في المرحلة 15)"""
    logger.info("📝 Paper Trading Mode - Will be implemented in Phase 15")
    logger.info("💡 This mode will track signals without real execution")
    pass


def show_config():
    """عرض الإعدادات الحالية"""
    try:
        from config.settings import (
            DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS, DEFAULT_TRADING,
            DEFAULT_REGIME, DEFAULT_API
        )
        
        print("=" * 70)
        print("🔧 Crypto Signal Bot - Current Configuration")
        print("=" * 70)
        
        print("\n📊 Scoring Weights (Total: 100):")
        print("-" * 70)
        for category, total in DEFAULT_WEIGHTS.get_category_totals().items():
            print(f"   {category:<25}: {total:>5.1f} points")
        
        print(f"\n🎯 Signal Thresholds:")
        print("-" * 70)
        print(f"   VERY STRONG BUY: ≥ {DEFAULT_THRESHOLDS.very_strong_buy_min}")
        print(f"   STRONG BUY:      ≥ {DEFAULT_THRESHOLDS.strong_buy_min}")
        print(f"   BUY:             ≥ {DEFAULT_THRESHOLDS.buy_min}")
        print(f"   WATCHLIST:       ≥ {DEFAULT_THRESHOLDS.watchlist_min}")
        
        print(f"\n⚙️ Trading Parameters:")
        print("-" * 70)
        print(f"   Min Volume 24h:  ${DEFAULT_THRESHOLDS.min_volume_24h_usd:,.0f}")
        print(f"   Min R:R (TP1):   {DEFAULT_THRESHOLDS.min_rr_tp1}:1")
        print(f"   Min R:R (TP2):   {DEFAULT_THRESHOLDS.min_rr_tp2}:1")
        print(f"   Cooldown:        {DEFAULT_THRESHOLDS.cooldown_hours} hours")
        
        print(f"\n🌐 API Endpoints:")
        print("-" * 70)
        print(f"   MEXC:       {DEFAULT_API.mexc_base_url}")
        print(f"   CoinGecko:  {DEFAULT_API.coingecko_base_url}")
        print(f"   Fear&Greed: {DEFAULT_API.alternative_me_url}")
        
        print("\n✅ All configurations loaded successfully")
        print("=" * 70)
        
    except Exception as e:
        logger.error(f"❌ Error loading configuration: {e}")
        raise


def run_self_test():
    """تشغيل اختبار ذاتي للتأكد من سلامة النظام"""
    logger.info("🧪 Running Self-Test...")
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: Settings Import
    try:
        from config.settings import DEFAULT_WEIGHTS
        assert DEFAULT_WEIGHTS.total() == 100.0
        logger.info("   ✅ Test 1: Settings import - PASSED")
        tests_passed += 1
    except Exception as e:
        logger.error(f"   ❌ Test 1: Settings import - FAILED ({e})")
        tests_failed += 1
    
    # Test 2: Scoring Engine Import
    try:
        from strategy.scoring import create_default_engine, MarketData
        engine = create_default_engine()
        assert engine is not None
        logger.info("   ✅ Test 2: Scoring engine creation - PASSED")
        tests_passed += 1
    except Exception as e:
        logger.error(f"   ❌ Test 2: Scoring engine creation - FAILED ({e})")
        tests_failed += 1
    
    # Test 3: Mock Signal Evaluation
    try:
        from strategy.scoring import MarketData
        mock_data = MarketData(
            symbol="TEST/USDT",
            current_price=100.0,
            open_24h=98.0,
            high_24h=101.0,
            low_24h=97.5,
            volume_24h=1000.0,
            quote_volume_24h=100_000.0,
        )
        result = engine.evaluate_signal(mock_data)
        assert result is not None
        assert hasattr(result, "total_score")
        assert hasattr(result, "decision")
        logger.info(f"   ✅ Test 3: Signal evaluation - PASSED (Score: {result.total_score})")
        tests_passed += 1
    except Exception as e:
        logger.error(f"   ❌ Test 3: Signal evaluation - FAILED ({e})")
        tests_failed += 1
    
    # Test 4: Directory Structure
    try:
        required_files = [
            "requirements.txt",
            "main.py",
            "config/settings.py",
            "strategy/scoring.py",
        ]
        for file in required_files:
            assert Path(file).exists(), f"Missing: {file}"
        logger.info("   ✅ Test 4: Directory structure - PASSED")
        tests_passed += 1
    except Exception as e:
        logger.error(f"   ❌ Test 4: Directory structure - FAILED ({e})")
        tests_failed += 1
    
    # Summary
    logger.info(f"\n📊 Self-Test Summary: {tests_passed} passed, {tests_failed} failed")
    
    if tests_failed == 0:
        logger.success("🎉 All tests passed! System is ready for Phase 3.")
    else:
        logger.error(f"⚠️ {tests_failed} test(s) failed. Please fix before proceeding.")
    
    return tests_failed == 0


# ═══════════════════════════════════════════════════════════════════════════
# Argument Parser
# ═══════════════════════════════════════════════════════════════════════════

def parse_arguments():
    """معالجة مدخلات سطر الأوامر"""
    parser = argparse.ArgumentParser(
        description="Crypto Signal Bot - Professional Telegram Signals",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
أمثلة على الاستخدام:
  python main.py                   # تشغيل البوت في وضع المراقبة
  python main.py --test            # تشغيل الاختبار الذاتي
  python main.py --show-config     # عرض الإعدادات الحالية
  python main.py --backtest        # وضع الـ Backtesting
  python main.py --paper           # وضع الـ Paper Trading
        """
    )
    
    parser.add_argument(
        "--test", 
        action="store_true",
        help="تشغيل اختبار ذاتي للنظام"
    )
    parser.add_argument(
        "--show-config",
        action="store_true",
        help="عرض الإعدادات الحالية والخروج"
    )
    parser.add_argument(
        "--backtest",
        action="store_true",
        help="تشغيل وضع Backtesting"
    )
    parser.add_argument(
        "--paper",
        action="store_true",
        help="تشغيل وضع Paper Trading"
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default="INFO",
        help="مستوى Logging (default: INFO)"
    )
    
    return parser.parse_args()


# ═══════════════════════════════════════════════════════════════════════════
# Main Entry Point
# ═══════════════════════════════════════════════════════════════════════════

def main():
    """الدالة الرئيسية"""
    # معالجة المدخلات
    args = parse_arguments()
    
    # تهيئة البيئة
    setup_environment()
    
    # إعداد Logging
    setup_logging(
        level=args.log_level,
        log_to_file=os.getenv("LOG_TO_FILE", "true").lower() == "true"
    )
    
    logger.info("=" * 70)
    logger.info("🤖 Crypto Signal Bot - Starting Up")
    logger.info(f"⏰ Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"🐍 Python: {sys.version.split()[0]}")
    logger.info("=" * 70)
    
    try:
        # تحديد وضع التشغيل
        if args.test:
            success = run_self_test()
            sys.exit(0 if success else 1)
        
        elif args.show_config:
            show_config()
            sys.exit(0)
        
        elif args.backtest:
            run_backtest_mode()
            sys.exit(0)
        
        elif args.paper:
            run_paper_mode()
            sys.exit(0)
        
        else:
            # وضع التشغيل العادي
            run_monitor_mode()
            sys.exit(0)
    
    except KeyboardInterrupt:
        logger.warning("⚠️ Received interrupt signal. Shutting down...")
        sys.exit(0)
    
    except Exception as e:
        logger.exception(f"❌ Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
