"""
Telegram Signal Broadcaster.
Renders the exact Arabic CRYPTO HAND SIGNAL layout and dispatches messages via Telegram API.
"""

from datetime import datetime, timezone
from typing import Optional
import requests

from src.strategy.confluence_engine import ConfluenceReport
from src.strategy.pivot_engine import PivotAnalysisResult
from src.strategy.bottom_detector import BottomDetectionResult
from src.strategy.trade_mechanics import TradePlan
from src.data.mexc_client import OrderBookWallResult


def format_crypto_hand_signal(
    symbol_raw: str,
    change_24h: float,
    confluence: ConfluenceReport,
    pivot: PivotAnalysisResult,
    bottom: BottomDetectionResult,
    trade: TradePlan,
    wall: OrderBookWallResult
) -> str:
    """Formats the signal using the exact canonical CRYPTO HAND SIGNAL template."""
    clean_symbol = symbol_raw.replace("/", "")
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    message = f"""👑 CRYPTO HAND SIGNAL 👑
━━━━━━━━━━━━━━━━━━━━━━━━━━

🚀 {clean_symbol}

⚡ القوة: {confluence.active_engines_count}/3 محركات
🔗 المصادر: {confluence.active_sources}
📊 الثقة: {confluence.confidence_score:.1f}%

━━━━━━━━━━━━━━━━━━━━━━━━━━
💰 بيانات التداول:
   • السعر الحالي: {trade.entry_price:.6f}
   • التغير 24h: {change_24h:+.1f}%

🛑 وقف الخسارة: {trade.stop_loss_price:.6f}
   • المسافة: {trade.stop_loss_distance_pct:.2f}%

🎯 الأهداف:
   TP1: {trade.tp1_price:.6f} (1:{trade.tp1_rr_ratio:.1f} | {trade.tp1_gain_pct:+.1f}%)
   TP2: {trade.tp2_price:.6f} (1:{trade.tp2_rr_ratio:.1f} | {trade.tp2_gain_pct:+.1f}%)
   TP3: {trade.tp3_price:.6f} (1:{trade.tp3_rr_ratio:.1f} | {trade.tp3_gain_pct:+.1f}%)

📊 نسب المخاطرة/العائد:
   ✅ الهدف 1: 1:{trade.tp1_rr_ratio:.1f}
   ⭐ الهدف 2: 1:{trade.tp2_rr_ratio:.1f}
   ⭐ الهدف 3: 1:{trade.tp3_rr_ratio:.1f}

📈 التريلينج ستوب (متحرك):
   • سعر التفعيل: {trade.trailing.activation_price:.6f}
   • مسافة التريل: {trade.trailing.trail_distance_pct:.2f}%
   • المستويات:
     ربح 2.0% → وقف جديد {trade.trailing.step_1_price:.6f}
     ربح 3.0% → وقف جديد {trade.trailing.step_2_price:.6f}
     ربح 5.0% → وقف جديد {trade.trailing.step_3_price:.6f}

💰 إدارة رأس المال:
   • حجم المركز: ${trade.position_size_usd:.2f}
   • المخاطرة: ${trade.dollar_risk_usd:.1f} ({trade.stop_loss_distance_pct:.1f}% من السعر)

📉 تحليل التقلب:
   • النوع: {bottom.volatility_type.value}
   • متوسط الحركة (15m): {bottom.avg_movement_15m_pct:.2f}%
   • الإطار الموصى: 15-30 دقيقة (سكالبينج سريع)

🧭 المنطقة المحورية (مفتاح الاتجاه):
   • السعر المحوري: {pivot.pivot_price:.6f}
   • المنطقة العليا (مقاومة): {pivot.pivot_high:.6f}
   • المنطقة السفلى (دعم): {pivot.pivot_low:.6f}
   • السعر الحالي: 📈 فوق المنطقة (صاعد)
   • البعد عن المحور: {pivot.distance_pct:+.2f}%
   • التوصية: ✅ مناسب للشراء

🧱 جدار السيولة الرئيسي:
   • السعر: {wall.wall_price:.6f}
   • القيمة: ${wall.wall_value_usd:,.0f}
   • جدران الشراء: {wall.buy_walls_count}
   • اتجاه الفريمات: 📈 صاعد قوي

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
• الالتزام بوقف الخسارة

🕒 {now_str}"""
    return message


def send_telegram_alert(message_text: str, bot_token: str, chat_id: str) -> bool:
    """Sends the formatted message to Telegram."""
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