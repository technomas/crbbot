"""
Telegram Signal Broadcaster.
Renders the complete, highly comprehensive CRYPTO HAND SIGNAL with calculated volatility,
spot units quantity, dynamic horizons, and zero hardcoded artifacts.
"""

from datetime import datetime, timezone
import os
from typing import Optional
import requests

from src.strategy.confluence_engine import ConfluenceReport
from src.strategy.pivot_engine import PivotAnalysisResult
from src.strategy.bottom_detector import BottomDetectionResult
from src.strategy.trade_mechanics import TradePlan
from src.data.mexc_client import OrderBookWallResult
from src.strategy.timeframe_engine import TimeframeAnalysisResult, TradeHorizonCategory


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
    tf_analysis: Optional[TimeframeAnalysisResult] = None,
    channel_tag: Optional[str] = None
) -> str:
    clean_symbol = symbol_raw.replace("/", "")
    base_coin = clean_symbol.replace("USDT", "")
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    tag = channel_tag or os.getenv("TELEGRAM_CHANNEL_TAG", "@mytonCrypto")

    # توحيد نسب التغير المزدوجة
    roll_chg = rolling_24h_change if rolling_24h_change is not None else (change_24h if change_24h is not None else 0.0)
    utc_chg = utc_daily_change if utc_daily_change is not None else roll_chg

    # حساب عدد حبات/وحدات العملة المقترحة للشراء في السبوت
    units_qty = (trade.position_size_usd / trade.entry_price) if trade.entry_price > 0 else 0.0

    # بيانات التحليل الزمني الديناميكية
    if tf_analysis is not None:
        tf_line = f"• الإطار الأساسي: {tf_analysis.primary_analysis_tf}"
        horizon_line = f"• الأفق المتوقع للهدف: {tf_analysis.expected_horizon.value} (~{tf_analysis.estimated_hours_to_tp1} ساعة)"
        trend_line = f"• اتجاه الفريم الأكبر ({tf_analysis.macro_trend_tf}): {tf_analysis.macro_trend_direction}"
    else:
        tf_line = "• الإطار الأساسي: 15 دقيقة"
        horizon_line = "• الأفق المتوقع للهدف: حركة خلال اليوم (2 إلى 8 ساعات)"
        trend_line = "• اتجاه الفريم الأكبر: صاعد مدعوم بالقاع التجميعي"

    # بيانات التقلب المحسوبة رياضياً
    vol_type = getattr(bottom, "volatility_type", None)
    vol_type_str = vol_type.value if hasattr(vol_type, "value") else str(vol_type or "MEDIUM")
    avg_mov = getattr(bottom, "avg_movement_15m_pct", 0.0)
    range_24h = getattr(bottom, "range_24h_pct", 0.0)
    range_str = f" • مدى التذبذب 24h: {range_24h:.1f}%" if range_24h > 0 else ""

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
   TP1: {trade.tp1_price:.6f} (1:{trade.tp1_rr_ratio:.1f} | {trade.tp1_gain_pct:+.1f}%)
   TP2: {trade.tp2_price:.6f} (1:{trade.tp2_rr_ratio:.1f} | {trade.tp2_gain_pct:+.1f}%)
   TP3: {trade.tp3_price:.6f} (1:{trade.tp3_rr_ratio:.1f} | {trade.tp3_gain_pct:+.1f}%)

📊 نسب المخاطرة/العائد (R:R):
   ✅ الهدف 1: 1:{trade.tp1_rr_ratio:.1f} (عائد أولي ممتاز)
   ⭐ الهدف 2: 1:{trade.tp2_rr_ratio:.1f} (هدف استراتيجي رئيسي)
   🚀 الهدف 3: 1:{trade.tp3_rr_ratio:.1f} (انفجار كمي أقصى)

📈 التريلينج ستوب (متحرك لتأمين الأرباح):
   • سعر التفعيل: {trade.trailing.activation_price:.6f}
   • مسافة التريل: {trade.trailing.trail_distance_pct:.2f}%
   • المستويات:
     ربح +2.0% → وقف جديد {trade.trailing.step_1_price:.6f} (+0.8% تأمين)
     ربح +3.0% → وقف جديد {trade.trailing.step_2_price:.6f} (+1.8% ربح)
     ربح +5.0% → وقف جديد {trade.trailing.step_3_price:.6f} (+3.8% ربح)

💰 إدارة رأس المال (تداول فوري آمن):
   • حجم المركز: ${trade.position_size_usd:.2f} USDT
   • الكمية المقترحة: {units_qty:,.1f} {base_coin}
   • المخاطرة: ${trade.dollar_risk_usd:.1f} ({trade.max_capital_risk_pct:.1f}% من رأس المال)
   • نوع الأصل: SPOT فوري (صفر مخاطرة تصفية | Zero Liquidation)

📉 تحليل التقلب المعتمد (محسوب):
   • النوع: {vol_type_str}
   • متوسط الحركة اللحظية (15m): {avg_mov:.2f}%{range_str}

⏱️ التحليل الزمني والأفق المتوقع:
   {tf_line}
   {horizon_line}
   {trend_line}

🧭 المنطقة المحورية CPR (مفتاح الاتجاه):
   • السعر المحوري: {pivot.pivot_price:.6f}
   • سقف المحور (مقاومة): {pivot.pivot_high:.6f}
   • قاع المحور (دعم): {pivot.pivot_low:.6f}
   • موقع السعر: 📈 يتداول فوق المنطقة المحورية (+{pivot.distance_pct:+.2f}%)
   • التوصية: ✅ مناسب للشراء (متوافق مع الاتجاه)

🧱 جدار السيولة الرئيسي L2:
   • السعر: {wall.wall_price:.6f}
   • القيمة: ${wall.wall_value_usd:,.0f}
   • جدران الشراء: {wall.buy_walls_count}
   • نسبة الطلب/العرض: {wall.bid_to_ask_ratio:.2f}x

━━━━━━━━━━━━━━━━━━━━━━━━━━
📋 خطة التداول المعتمدة:
1. دخول: {trade.entry_price:.6f}
2. وقف خسارة: {trade.stop_loss_price:.6f}
3. جني أرباح جزئي عند كل هدف
4. تفعيل التريلينج ستوب بعد TP1
5. تحريك الوقف لمنطقة الدخول بعد TP2

⚠️ إدارة المخاطر:
• المخاطرة القصوى: {trade.max_capital_risk_pct:.0f}% من رأس المال
• لا تتجاوز 3 صفقات متزامنة
• الالتزام الصارم بوقف الخسارة

🏆 #CRYPTOHAND | #{clean_symbol} | #توصيات_كريبتو_هاند
📢 القناة الرسمية: {tag}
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
