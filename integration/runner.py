"""
==============================================================================
Crypto Signal Bot - Signal Runner (Main Loop)
==============================================================================
حلقة التشغيل الرئيسية التي تربط كل المكونات:

Scan → Analyze → Score → Cooldown → Send → Store

المنطق:
1. مسح العملات عالية السيولة
2. تحليل كل عملة عبر SignalPipeline
3. حفظ النتيجة في SignalStore (دائماً)
4. إذا كانت إشارة قابلة للتداول + Cooldown منتهي:
   - إرسال عبر Telegram
   - تسجيل الإرسال
==============================================================================
"""

import logging
from typing import List, Optional

from integration.pipeline import SignalPipeline
from integration.scanner import SymbolScanner
from storage.signals import SignalStore, CooldownManager
from telegram.sender import TelegramSender
from strategy.scoring import SignalResult, SignalDecision

logger = logging.getLogger(__name__)


# القرارات القابلة للإرسال
TRADEABLE_DECISIONS = {
    SignalDecision.BUY,
    SignalDecision.STRONG_BUY,
    SignalDecision.VERY_STRONG_BUY,
}


class SignalRunner:
    """
    مشغل الإشارات الرئيسي
    
    الاستخدام:
        runner = SignalRunner()
        results = runner.run(send=True)
    """
    
    def __init__(
        self,
        max_symbols: int = 20,
        send_enabled: bool = True,
        pipeline: Optional[SignalPipeline] = None,
    ):
        self.max_symbols = max_symbols
        self.send_enabled = send_enabled
        
        # المكونات
        self.pipeline = pipeline or SignalPipeline()
        self.scanner = SymbolScanner(self.pipeline.market_data)
        self.store = SignalStore()
        self.cooldown = CooldownManager(self.store)
        self.sender = TelegramSender()
        
        # عدادات
        self.analyzed_count = 0
        self.sent_count = 0
        self.rejected_count = 0
        
        logger.info("🏃 SignalRunner initialized")
    
    def run(self, symbols: Optional[List[str]] = None) -> List[SignalResult]:
        """
        تشغيل دورة تحليل كاملة
        
        Args:
            symbols: قائمة عملات مخصصة (اختياري). إذا None، يتم المسح تلقائياً
        
        Returns:
            قائمة النتائج
        """
        logger.info("🏃 Starting signal run")
        
        # 1. تحديد العملات
        if symbols is None:
            symbols = self.scanner.get_top_symbols(limit=self.max_symbols)
        
        logger.info(f"📋 Analyzing {len(symbols)} symbols")
        
        results = []
        
        # 2. تحليل كل عملة
        for symbol in symbols:
            try:
                result = self._process_symbol(symbol)
                if result:
                    results.append(result)
            except Exception as e:
                logger.error(f"❌ Error processing {symbol}: {e}")
                continue
        
        # 3. ملخص
        self._log_summary(results)
        
        return results
    
    def _process_symbol(self, symbol: str) -> Optional[SignalResult]:
        """معالجة عملة واحدة"""
        logger.info(f"🔍 Analyzing {symbol}")
        
        # تحليل
        result = self.pipeline.analyze_symbol(symbol)
        self.analyzed_count += 1
        
        # حفظ دائماً (للسجل)
        self.store.save_signal(result, sent=False)
        
        # فحص إذا كانت قابلة للإرسال
        if result.decision in TRADEABLE_DECISIONS and result.mandatory_checks_passed:
            # فحص Cooldown
            can_send, reason = self.cooldown.can_send(symbol)
            
            if can_send:
                self._send_signal(symbol, result)
            else:
                logger.info(f"⏰ {symbol}: Cooldown active ({reason})")
                self.rejected_count += 1
        else:
            logger.info(
                f"🚫 {symbol}: NO TRADE "
                f"(score={result.total_score:.0f}, decision={result.decision.value})"
            )
            self.rejected_count += 1
        
        return result
    
    def _send_signal(self, symbol: str, result: SignalResult) -> None:
        """إرسال إشارة"""
        if not self.send_enabled:
            logger.info(f"📴 Send disabled. Would send: {symbol}")
            return
        
        if not self.sender.is_configured:
            logger.warning(f"⚠️ Telegram not configured. Skipping send for {symbol}")
            return
        
        try:
            self.sender.send_signal(result)
            self.store.mark_sent(symbol)
            self.sent_count += 1
            logger.info(f"📤 Signal sent for {symbol}")
        except Exception as e:
            logger.error(f"❌ Failed to send signal for {symbol}: {e}")
    
    def _log_summary(self, results: List[SignalResult]) -> None:
        """تسجيل ملخص الدورة"""
        tradeable = [r for r in results if r.decision in TRADEABLE_DECISIONS]
        
        logger.info("=" * 60)
        logger.info(f"🏁 Run Summary:")
        logger.info(f"   Analyzed: {self.analyzed_count}")
        logger.info(f"   Tradeable: {len(tradeable)}")
        logger.info(f"   Sent: {self.sent_count}")
        logger.info(f"   Rejected/No-Trade: {self.rejected_count}")
        logger.info("=" * 60)
        
        if tradeable:
            logger.info("🟢 Tradeable signals:")
            for r in tradeable:
                logger.info(f"   • {r.symbol}: {r.total_score:.0f}/100 ({r.decision.value})")
    
    def close(self) -> None:
        """إغلاق الموارد"""
        self.pipeline.close()
        logger.info("🔌 SignalRunner closed")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s"
    )
    
    print("=" * 70)
    print("🏃 Signal Runner - Integration Test")
    print("=" * 70)
    
    # تشغيل على عدد قليل من العملات للاختبار
    runner = SignalRunner(max_symbols=5, send_enabled=False)
    
    try:
        results = runner.run()
        
        print(f"\n{'='*70}")
        print(f"📊 Results:")
        for r in results:
            print(f"   {r.symbol}: {r.total_score:.0f}/100 → {r.decision.value}")
        print(f"{'='*70}")
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        runner.close()
