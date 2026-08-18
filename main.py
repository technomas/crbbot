#!/usr/bin/env python3
"""
==============================================================================
Crypto Signal Bot - Main Entry Point
==============================================================================
نقطة الدخول الرئيسية

الاستخدام:
    python main.py --test              # اختبار ذاتي
    python main.py --show-config       # عرض الإعدادات
    python main.py --scan              # تشغيل دورة تحليل كاملة
    python main.py --scan --send       # تحليل + إرسال لـ Telegram
    python main.py --symbols BTCUSDT ETHUSDT   # تحليل عملات محددة
==============================================================================
"""

import os
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

try:
    from dotenv import load_dotenv
    from loguru import logger
except ImportError:
    import logging as logger
    logger.basicConfig(level=logging.INFO)

# استيراد logging العادي للمكونات
import logging


def setup_environment():
    """تهيئة البيئة"""
    env_path = Path(__file__).parent / ".env"
    if env_path.exists():
        try:
            load_dotenv(env_path)
        except Exception:
            pass
    
    for dir_name in ["logs", "data", "data/state", "cache"]:
        (Path(__file__).parent / dir_name).mkdir(parents=True, exist_ok=True)


def setup_logging(level: str = "INFO"):
    """إعداد logging"""
    logging.basicConfig(
        level=getattr(logging, level),
        format="%(asctime)s - %(levelname)s - %(message)s",
    )


def run_self_test():
    """اختبار ذاتي"""
    logging.basicConfig(level=logging.INFO)
    print("=" * 70)
    print("🧪 Self Test")
    print("=" * 70)
    
    tests_passed = 0
    tests_failed = 0
    
    # Test 1: Settings
    try:
        from config.settings import DEFAULT_WEIGHTS
        assert DEFAULT_WEIGHTS.total() == 100.0
        print("   ✅ Settings")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ Settings: {e}")
        tests_failed += 1
    
    # Test 2: Scoring
    try:
        from strategy.scoring import create_default_engine
        create_default_engine()
        print("   ✅ Scoring Engine")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ Scoring: {e}")
        tests_failed += 1
    
    # Test 3: MTF
    try:
        from strategy.mtf import create_default_analyzer
        create_default_analyzer()
        print("   ✅ MTF Analyzer")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ MTF: {e}")
        tests_failed += 1
    
    # Test 4: Indicators
    try:
        from indicators.technical import TechnicalIndicators
        TechnicalIndicators()
        print("   ✅ Indicators")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ Indicators: {e}")
        tests_failed += 1
    
    # Test 5: Storage
    try:
        from storage.signals import SignalStore
        SignalStore()
        print("   ✅ Storage")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ Storage: {e}")
        tests_failed += 1
    
    # Test 6: Telegram Formatter
    try:
        from telegram.formatter import SignalFormatter
        SignalFormatter()
        print("   ✅ Telegram Formatter")
        tests_passed += 1
    except Exception as e:
        print(f"   ❌ Telegram: {e}")
        tests_failed += 1
    
    print(f"\n📊 {tests_passed} passed, {tests_failed} failed")
    return tests_failed == 0


def run_scan(symbols=None, send=False, max_symbols=20):
    """تشغيل دورة تحليل"""
    from integration.runner import SignalRunner
    
    runner = SignalRunner(max_symbols=max_symbols, send_enabled=send)
    
    try:
        results = runner.run(symbols=symbols)
        
        print(f"\n{'='*70}")
        print(f"📊 Final Results:")
        for r in results:
            emoji = "🟢" if r.decision.value in ["BUY", "STRONG_BUY", "VERY_STRONG_BUY"] else "⚪"
            print(f"   {emoji} {r.symbol}: {r.total_score:.0f}/100 → {r.decision.value}")
        print(f"{'='*70}")
        
        return results
    finally:
        runner.close()


def show_config():
    """عرض الإعدادات"""
    from config.settings import create_default_configs
    
    configs = create_default_configs()
    
    print("=" * 70)
    print("🔧 Configuration")
    print("=" * 70)
    print(f"   Weights Total: {configs['weights'].total()}/100")
    print(f"   Timeframes: {configs['trading'].timeframes}")
    print(f"   Buy Threshold: {configs['thresholds'].buy_min}")
    print("=" * 70)


def parse_arguments():
    parser = argparse.ArgumentParser(description="Crypto Signal Bot")
    
    parser.add_argument("--test", action="store_true", help="Self test")
    parser.add_argument("--show-config", action="store_true", help="Show config")
    parser.add_argument("--scan", action="store_true", help="Run analysis scan")
    parser.add_argument("--send", action="store_true", help="Send signals to Telegram")
    parser.add_argument("--symbols", nargs="+", help="Specific symbols")
    parser.add_argument("--max-symbols", type=int, default=20, help="Max symbols to scan")
    parser.add_argument("--log-level", default="INFO")
    
    return parser.parse_args()


def main():
    args = parse_arguments()
    
    setup_environment()
    setup_logging(args.log_level)
    
    if args.test:
        success = run_self_test()
        sys.exit(0 if success else 1)
    
    elif args.show_config:
        show_config()
        sys.exit(0)
    
    elif args.scan or args.symbols:
        run_scan(symbols=args.symbols, send=args.send, max_symbols=args.max_symbols)
        sys.exit(0)
    
    else:
        # الوضع الافتراضي: اختبار
        print("💡 Usage: python main.py --scan [--send]")
        print("   python main.py --test")
        sys.exit(0)


if __name__ == "__main__":
    main()
