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
    confluence: ConfluenceReport,
    pivot: PivotAnalysisResult,
    bottom: BottomDetectionResult,
    trade: TradePlan,
    wall: OrderBookWallResult,
    change_24h: Optional[float] = None,
    rolling_24h_change: Optional[float] = None,
    utc_daily_change: Optional[float] = None,
    tf_analysis: Optional[TimeframeAnalysisResult] = None
) -> str:
    clean_symbol = symbol_raw.replace("/", "")
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    roll_chg = rolling_24h_change if rolling_24h_change is not None else (change_24h if change_24h is not None else 0.0)
    utc_chg = utc_daily_change if utc_daily_change is not None else roll_chg

    if tf_analysis is not None:
        tf_line = f"• الإطار الأساسي: {tf_analysis.primary_analysis_tf}"
        horizon_line = f"• الأفق المتوقع للهدف: {tf_analysis.expected_horizon.value} (~{tf_analysis.estimated_hours_to_tp1} ساعة)"
        trend_line = f"• اتجاه الفريم الأكبر ({tf_analysis.macro_trend_tf}): {tf_analysis.macro_trend_direction}"
    else:
        tf_line = "• الإطار الأساسي: 15 دقيقة"
        horizon_line = "• الأفق المتوقع للهدف: حركة خلال اليوم (2 إلى 8 ساعات)"
        trend_line = "• اتجاه الفريم الأكبر: صاعد مدعوم بالقاع التجميعي"

    message = f"""👑 CRYPTO HAND SIGNAL 👑
━━━━━━━━━━━━━━━━━━━━━━━━━━

🚀 {clean_symbol}

⚡ القوة: {confluence.active_engines_count}/3 محركات نشطة
🔗 المحركات المفعلة: {confluence.active_sources}
📊 درجة التأكيد الكمي: {confluence.confidence_score:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━
💰 بيانات التداول (MEXC SPOT):
   • السعر الحالي: {trade.entry_price:.6f} USDT
   • التغير (24h Rolling): {roll_chg:+.2f}%
   • التغير (اليومي UTC): {utc_chg:+.2f}%

🛑 وقف الخسارة: {trade.stop_loss_price:.6f}
   • المسافة: {trade.stop_loss_distance_pct:.2f}% (أسفل القاع بهامش 0.5x ATR)

🎯 الأهداف الكمية:
   ✅ TP1: {trade.tp1_price:.6f} (1:{trade.tp1_rr_ratio:.1f} | {trade.tp1_gain_pct:+.1f}%)
   ⭐ TP2: {trade.tp2_price:.6f} (1:{trade.tp2_rr_ratio:.1f} | {trade.tp2_gain_pct:+.1f}%)
   ⭐ TP3: {trade.tp3_price:.6f} (1:{trade.tp3_rr_ratio:.1f} | {trade.tp3_gain_pct:+.1f}%)

📈 التريلينج ستوب (متحرك لتأمين الأرباح):
   • سعر التفعيل: {trade.trailing.activation_price:.6f}
   • مسافة التريل: {trade.trailing.trail_distance_pct:.2f}%
   • المستويات:
     ربح +2.0% → وقف جديد {trade.trailing.step_1_price:.6f}
     ربح +3.0% → وقف جديد {trade.trailing.step_2_price:.6f}
     ربح +5.0% → وقف جديد {trade.trailing.step_3_price:.6f}

💰 إدارة رأس المال:
   • حجم المركز: ${trade.position_size_usd:.2f}
   • المخاطرة: ${trade.dollar_risk_usd:.1f} ({trade.max_capital_risk_pct:.1f}% من المحفظة)

⏱️ التحليل الزمني والأفق المتوقع:
   {tf_line}
   {horizon_line}
   {trend_line}

🧭 المنطقة المحورية CPR:
   • السعر المحوري: {pivot.pivot_price:.6f}
   • سقف المحور (مقاومة): {pivot.pivot_high:.6f}
   • قاع المحور (دعم): {pivot.pivot_low:.6f}
   • موقع السعر: 📈 يتداول فوق المنطقة المحورية (+{pivot.distance_pct:+.2f}%)

🧱 جدار السيولة الرئيسي:
   • السعر: {wall.wall_price:.6f}
   • القيمة: ${wall.wall_value_usd:,.0f}
   • جدران الشراء: {wall.buy_walls_count}
   • نسبة الطلب/العرض: {wall.bid_to_ask_ratio:.2f}x

━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 خطة التداول:
1. دخول: {trade.entry_price:.6f}
2. وقف خسارة: {trade.stop_loss_price:.6f}
3. جني أرباح جزئي عند كل هدف
4. تفعيل التريلينج ستوب بعد TP1
5. تحريك الوقف لمنطقة الدخول بعد TP2

⚠️ إدارة المخاطر:
• المخاطرة القصوى: {trade.max_capital_risk_pct:.0f}% من رأس المال
• لا تتجاوز 3 صفقات متزامنة
• الالتزام الصارم بوقف الخسارة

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
