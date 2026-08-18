"""
==============================================================================
Crypto Signal Bot - Telegram Signal Formatter
==============================================================================
تنسيق رسائل الإشارات باللغة العربية بصيغة HTML

الميزات:
- تنسيق احترافي مع Emojis
- HTML escaping لمنع الأخطاء
- تنسيق الأسعار الذكي (عدد عشري متغير)
- تقسيم الرسائل الطويلة
- تضمين تحذير المخاطر الإلزامي
==============================================================================
"""

import html
from datetime import datetime, timezone
from typing import List, Optional

from strategy.scoring import SignalResult, SignalDecision

try:
    from config.settings import DEFAULT_TELEGRAM
except ImportError:
    DEFAULT_TELEGRAM = None


class SignalFormatter:
    """
    منسق رسائل الإشارات
    
    الاستخدام:
        formatter = SignalFormatter()
        message = formatter.format_signal(result)
    """
    
    SEPARATOR = "━━━━━━━━━━━━"
    
    def __init__(self, include_score_breakdown: bool = False):
        self.include_score_breakdown = include_score_breakdown
    
    # ─────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────
    
    @staticmethod
    def _esc(text) -> str:
        """HTML escape لمنع كسر التنسيق"""
        return html.escape(str(text))
    
    @staticmethod
    def _fmt_price(price: Optional[float]) -> str:
        """تنسيق السعر بعدد عشري ذكي حسب حجمه"""
        if price is None:
            return "N/A"
        
        if price >= 1000:
            return f"{price:,.2f}"
        elif price >= 1:
            return f"{price:,.4f}"
        elif price >= 0.01:
            return f"{price:.6f}"
        else:
            return f"{price:.8f}"
    
    @staticmethod
    def _fmt_time() -> str:
        """الوقت الحالي بصيغة UTC"""
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    
    @staticmethod
    def _trend_emoji(decision: SignalDecision) -> str:
        """رمز الاتجاه حسب القرار"""
        if decision in [SignalDecision.VERY_STRONG_BUY, SignalDecision.STRONG_BUY]:
            return "🟢"
        elif decision == SignalDecision.BUY:
            return "🟡"
        else:
            return "⚪"
    
    @staticmethod
    def _regime_arabic(regime) -> str:
        """ترجمة حالة السوق للعربية"""
        if regime is None:
            return "غير محدد"
        
        mapping = {
            "BULL": "صاعد 🟢",
            "BEAR": "هابط 🔴",
            "SIDEWAYS": "جانبي ⚪",
            "HIGH_VOLATILITY": "تقلب عالي 🟠",
        }
        return mapping.get(regime.value, regime.value)
    
    @staticmethod
    def _decision_header(decision: SignalDecision) -> str:
        """العنوان الرئيسي حسب قوة الإشارة"""
        if decision == SignalDecision.VERY_STRONG_BUY:
            return "🚨🔥 فرصة شراء قوية جداً"
        elif decision == SignalDecision.STRONG_BUY:
            return "🚨 فرصة شراء قوية"
        elif decision == SignalDecision.BUY:
            return "🚨 فرصة شراء محتملة"
        else:
            return "📊 إشارة"
    
    # ─────────────────────────────────────────────────────────────────────
    # Main Formatters
    # ─────────────────────────────────────────────────────────────────────
    
    def format_signal(self, result: SignalResult) -> str:
        """
        تنسيق رسالة إشارة كاملة
        
        Args:
            result: نتيجة التقييم من ScoringEngine
        
        Returns:
            رسالة HTML جاهزة للإرسال
        """
        lines = []
        
        # ── العنوان ─
        lines.append(f"<b>{self._esc(self._decision_header(result.decision))}</b>")
        lines.append("")
        
        # ── المعلومات الأساسية ──
        symbol = self._esc(result.symbol.replace("USDT", "/USDT"))
        lines.append(f"🪙 <b>العملة:</b> {symbol}")
        lines.append(f"📊 <b>الفريم الرئيسي:</b> 1H")
        lines.append(f"🔥 <b>قوة الإشارة:</b> {result.total_score:.0f}/100")
        lines.append(f"📈 <b>الاتجاه:</b> {self._regime_arabic(result.market_regime)}")
        lines.append(f"{self._trend_emoji(result.decision)} <b>القرار:</b> {self._esc(result.decision.value)}")
        lines.append("")
        
        # ── مستويات التداول ──
        if result.entry_zone_low and result.entry_zone_high:
            lines.append(
                f"💰 <b>Entry Zone:</b> "
                f"${self._fmt_price(result.entry_zone_low)} – ${self._fmt_price(result.entry_zone_high)}"
            )
        if result.entry_price:
            lines.append(f"💵 <b>Entry:</b> ${self._fmt_price(result.entry_price)}")
        if result.stop_loss:
            lines.append(f"🛑 <b>Stop Loss:</b> ${self._fmt_price(result.stop_loss)}")
        if result.take_profit_1:
            lines.append(f"🎯 <b>TP1:</b> ${self._fmt_price(result.take_profit_1)}")
        if result.take_profit_2:
            lines.append(f"🎯 <b>TP2:</b> ${self._fmt_price(result.take_profit_2)}")
        if result.take_profit_3:
            lines.append(f"🎯 <b>TP3:</b> ${self._fmt_price(result.take_profit_3)}")
        
        # ── Risk/Reward ──
        if result.risk_reward_tp2:
            lines.append(f"📊 <b>Risk/Reward (TP2):</b> 1:{result.risk_reward_tp2:.1f}")
        
        lines.append(self.SEPARATOR)
        
        # ── أسباب الإشارة ──
        lines.append("<b>🔎 أسباب الإشارة:</b>")
        reasons = self._filter_reasons(result.reasons)
        if reasons:
            for reason in reasons:
                lines.append(f"{self._esc(reason)}")
        else:
            lines.append("✅ توافق العوامل الفنية")
        
        # ── Score Breakdown (اختياري) ──
        if self.include_score_breakdown and result.score_by_category:
            lines.append(self.SEPARATOR)
            lines.append("<b>📊 توزيع النقاط:</b>")
            for cat, score in result.score_by_category.items():
                if score > 0:
                    lines.append(f"• {self._esc(cat)}: {score:.1f}")
        
        lines.append(self.SEPARATOR)
        
        # ── تحذير المخاطر (إلزامي) ──
        lines.append("⚠️ <b>ملاحظة:</b> هذه إشارة تحليلية وليست ضمانًا للربح.")
        lines.append("💼 تداول بحكمة ولا تخاطر بأكثر مما تتحمل.")
        lines.append(self.SEPARATOR)
        
        # ── الوقت ──
        lines.append(f"⏰ <b>وقت الإشارة:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    def format_watchlist(self, result: SignalResult) -> str:
        """تنسيق رسالة WATCHLIST (إشارة ضعيفة - للمراقبة فقط)"""
        lines = []
        lines.append(f"👀 <b>قائمة المراقبة</b>")
        lines.append("")
        symbol = self._esc(result.symbol.replace("USDT", "/USDT"))
        lines.append(f"🪙 <b>العملة:</b> {symbol}")
        lines.append(f"📊 <b>القوة:</b> {result.total_score:.0f}/100 (أقل من عتبة الإرسال)")
        lines.append("")
        lines.append("⏳ العملة تحت المراقبة - لا تدخل الآن.")
        lines.append(self.SEPARATOR)
        lines.append(f"⏰ <b>الوقت:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    def format_no_trade(self, symbol: str, score: float, reason: str = "") -> str:
        """تنسيق رسالة NO TRADE (لا توجد فرصة)"""
        lines = []
        lines.append(f"🚫 <b>لا توجد فرصة تداول</b>")
        lines.append("")
        lines.append(f"🪙 <b>العملة:</b> {self._esc(symbol)}")
        lines.append(f"📊 <b>القوة:</b> {score:.0f}/100")
        if reason:
            lines.append(f"📝 <b>السبب:</b> {self._esc(reason)}")
        lines.append("")
        lines.append("✅ الانتظار أفضل من صفقة ضعيفة.")
        lines.append(self.SEPARATOR)
        lines.append(f"⏰ <b>الوقت:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    def format_error(self, symbol: str, error: str) -> str:
        """تنسيق رسالة خطأ"""
        lines = []
        lines.append(f"❌ <b>خطأ في التحليل</b>")
        lines.append("")
        lines.append(f"🪙 <b>العملة:</b> {self._esc(symbol)}")
        lines.append(f"⚠️ <b>الخطأ:</b> {self._esc(error[:200])}")
        lines.append(self.SEPARATOR)
        lines.append(f"⏰ <b>الوقت:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    def format_test(self) -> str:
        """رسالة اختبار الاتصال"""
        lines = []
        lines.append("✅ <b>Crypto Signal Bot</b>")
        lines.append("")
        lines.append("🤖 تم تفعيل البوت بنجاح!")
        lines.append("📡 البوت جاهز لإرسال الإشارات.")
        lines.append(self.SEPARATOR)
        lines.append(f"⏰ <b>الوقت:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    def format_daily_summary(self, results: List[SignalResult]) -> str:
        """تنسيق ملخص يومي لجميع النتائج"""
        lines = []
        lines.append("📋 <b>الملخص اليومي للتحليل</b>")
        lines.append(self.SEPARATOR)
        
        if not results:
            lines.append("لا توجد نتائج.")
        else:
            for r in results:
                emoji = "🟢" if r.is_tradeable() else "⚪"
                symbol = self._esc(r.symbol.replace("USDT", ""))
                lines.append(
                    f"{emoji} {symbol}: {r.total_score:.0f}/100 "
                    f"({r.decision.value})"
                )
        
        lines.append(self.SEPARATOR)
        lines.append(f"⏰ <b>الوقت:</b> {self._fmt_time()}")
        
        return "\n".join(lines)
    
    # ─────────────────────────────────────────────────────────────────────
    # Internal
    # ─────────────────────────────────────────────────────────────────────
    
    @staticmethod
    def _filter_reasons(reasons: List[str], max_count: int = 8) -> List[str]:
        """
        تصفية الأسباب لعرض الأهم فقط
        
        نعرض الأسباب الإيجابية (تبدأ بـ ✅ 🏆 🎯) أولاً
        """
        if not reasons:
            return []
        
        # الأسباب الإيجابية
        positive = [r for r in reasons if r.strip().startswith(("✅", "🏆", "", ""))]
        
        # إذا لم توجد إيجابية، نعرض الأولى
        selected = positive if positive else reasons[:max_count]
        
        return selected[:max_count]
    
    def split_message(self, message: str, max_length: int = 4096) -> List[str]:
        """
        تقسيم رسالة طويلة إلى أجزاء
        
        Args:
            message: الرسالة الكاملة
            max_length: الحد الأقصى لطول رسالة Telegram
        
        Returns:
            قائمة بالأجزاء
        """
        if len(message) <= max_length:
            return [message]
        
        parts = []
        current = ""
        
        for line in message.split("\n"):
            if len(current) + len(line) + 1 > max_length:
                parts.append(current)
                current = line
            else:
                current += ("\n" if current else "") + line
        
        if current:
            parts.append(current)
        
        return parts


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    from strategy.scoring import MarketData, ScoringEngine
    
    print("=" * 70)
    print("📱 Telegram Formatter - Test")
    print("=" * 70)
    
    # إنشاء نتيجة وهمية
    test_data = MarketData(
        symbol="BTCUSDT",
        current_price=65050.0,
        open_24h=64500.0,
        high_24h=65500.0,
        low_24h=64200.0,
        volume_24h=50000.0,
        quote_volume_24h=2_500_000_000.0,
        rsi={"1h": 55.0, "4h": 52.0},
        ema_fast={"1h": 64800.0, "4h": 64200.0},
        ema_slow={"1h": 64000.0, "4h": 62500.0},
        atr={"1h": 250.0},
        btc_price=65050.0,
        btc_change_4h=0.5,
        fear_greed_index=60,
        swing_lows={"1h": [64300.0, 64500.0]},
        swing_highs={"1h": [65200.0, 65500.0]},
        support_levels=[64500.0, 64000.0],
        resistance_levels=[66000.0, 67000.0],
    )
    
    engine = ScoringEngine()
    result = engine.evaluate_signal(test_data)
    
    formatter = SignalFormatter()
    
    print("\n📨 Signal Message Preview:")
    print("-" * 70)
    print(formatter.format_signal(result))
    print("-" * 70)
    
    print("\n📨 NO TRADE Message Preview:")
    print("-" * 70)
    print(formatter.format_no_trade("ETHUSDT", 55.0, "Score below threshold"))
    print("-" * 70)
    
    print("\n✅ Formatter test completed!")
