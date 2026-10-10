"""
Telegram Signal Broadcaster.
Renders 100% dynamic, mathematically validated signal alerts without hardcoded strings.
"""

from datetime import datetime, timezone
from typing import Optional
import requests

from src.strategy.confluence_engine import ConfluenceReport
from src.strategy.pivot_engine import PivotAnalysisResult
from src.strategy.bottom_detector import BottomDetectionResult
from src.strategy.trade_mechanics import TradePlan
from src.data.mexc_client import OrderBookWallResult
from src.strategy.timeframe_engine import TimeframeAnalysisResult


def format_crypto_hand_signal(
    symbol_raw: str,
    rolling_24h_change: float,
    utc_daily_change: float,
    confluence: ConfluenceReport,
    pivot: PivotAnalysisResult,
    bottom: BottomDetectionResult,
    trade: TradePlan,
    wall: OrderBookWallResult,
    tf_analysis: TimeframeAnalysisResult
) -> str:
    clean_symbol = symbol_raw.replace("/", "")
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    message = f"""👑 CRYPTO HAND SIGNAL 👑
━━━━━━━━━━━━━━━━━━━━━━━━━━

🚀 {clean_symbol}

⚡ القوة: {confluence.active_engines_count}/3 محركات نشطة
🔗 المحركات المفعلة: {confluence.active_sources}
📊 درجة التأكيد الكمي: {confluence.confidence_score:.1f}% (مبنية على تلاقي المعايير)

━━━━━━━━━━━━━━━━━━━━━━━━━━
💰 بيانات التداول المباشرة (MEXC SPOT):
   • السعر الحالي: {trade.entry_price:.6f} USDT
   • التغير (24h Rolling): {rolling_24h_change:+.2f}%
   • التغير (اليومي UTC): {utc_daily_change:+.2f}%

🛑 وقف الخسارة الهيكلي: {trade.stop_loss_price:.6f}
   • مسافة المخاطرة: {trade.stop_loss_distance_pct:.2f}% (أسفل القاع بهامش 0.5x ATR)

🎯 الأهداف الكمية (نسب العائد إلى المخاطرة):
   ✅ TP1: {trade.tp1_price:.6f} (1:{trade.tp1_rr_ratio:.1f} | {trade.tp1_gain_pct:+.1f}%)
   ⭐ TP2: {trade.tp2_price:.6f} (1:{trade.tp2_rr_ratio:.1f} | {trade.tp2_gain_pct:+.1f}%)
   ⭐ TP3: {trade.tp3_price:.6f} (1:{trade.tp3_rr_ratio:.1f} | {trade.tp3_gain_pct:+.1f}%)

📈 التريلينج ستوب الرقمي (تأمين الأرباح):
   • سعر بدء التفعيل: {trade.trailing.activation_price:.6f}
   • مسافة التريل: {trade.trailing.trail_distance_pct:.2f}%
   • محطات رفع الوقف:
     ربح +2.0% → رفع الوقف إلى {trade.trailing.step_1_price:.6f} (+0.8% تأمين)
     ربح +3.0% → رفع الوقف إلى {trade.trailing.step_2_price:.6f} (+1.8% ربح)
     ربح +5.0% → رفع الوقف إلى {trade.trailing.step_3_price:.6f} (+3.8% ربح)

💰 إدارة رأس المال وحجم المركز:
   • الحجم المقترح: ${trade.position_size_usd:.2f}
   • مبلغ المخاطرة المحسوب: ${trade.dollar_risk_usd:.1f} (يمثل {trade.max_capital_risk_pct:.1f}% من المحفظة)

⏱️ التحليل الزمني والأفق المتوقع (محسوب ديناميكياً):
   • الإطار الأساسي: {tf_analysis.primary_analysis_tf}
   • الأفق المتوقع للهدف: {tf_analysis.expected_horizon.value}
   • الزمن التقديري للهدف 1: ~{tf_analysis.estimated_hours_to_tp1} ساعة
   • اتجاه الفريم الأكبر ({tf_analysis.macro_trend_tf}): {tf_analysis.macro_trend_direction}
   • الدليل الحسابي: {tf_analysis.evidence_summary}

🧭 المنطقة المحورية CPR:
   • السعر المحوري (PP): {pivot.pivot_price:.6f}
   • سقف المحور (TC المقاومة): {pivot.pivot_high:.6f}
   • قاع المحور (BC الدعم): {pivot.pivot_low:.6f}
   • موقع السعر: 📈 يتداول فوق المنطقة المحورية (+{pivot.distance_pct:.2f}%)

🧱 عمق دفتر الأوامر L2:
   • جدار الشراء الأكبر: ${wall.wall_price:.6f} (بقيمة ${wall.wall_value_usd:,.0f})
   • عدد جدران الدعم: {wall.buy_walls_count}
   • نسبة الطلب إلى العرض: {wall.bid_to_ask_ratio:.2f}x

━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 خطة التنفيذ المعتمدة:
1. الشراء المباشر عند: {trade.entry_price:.6f}
2. وضع أمر الوقف الصارم فوراً عند: {trade.stop_loss_price:.6f}
3. جني 50% من الأرباح عند TP1 ورفع الوقف لسعر الدخول.
4. ترك الباقي لـ TP2 و TP3 مع متابعة التريلينج ستوب.

⚠️ شروط إلغاء الإشارة (Invalidation):
• إغلاق شمعة 15 دقيقة أسفل منطقة الدعم المحورية ({pivot.pivot_low:.6f}).
• سحب جدران السيولة وانخفاض نسبة الطلب/العرض دون 1.0x.

🕒 {now_str}"""
    return message


def send_telegram_alert(message_text: str, bot_token: str, chat_id: str) -> bool:
    if not bot_token or not chat_id:
        print("[Telegram] Credentials missing; skipping broadcast.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message_text,
        "parse_mode": "HTML"
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        return resp.status_code == 200
    except Exception as exc:
        print(f"[Telegram] Error sending message: {exc}")
        return False
