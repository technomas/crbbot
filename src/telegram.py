"""
تنسيق وإرسال تليجرام.

لا يتم طباعة أي أسرار في رسائل الخطأ.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Dict, Optional

import requests

from src.scoring import SignalDecision


def format_signal_message(
    decision: SignalDecision,
    feat: Dict[str, Any],
    liquidity: Optional[Dict[str, float]],
    pair: Any,
) -> str:
    """تنسيق رسالة الإشارة."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    score = decision.score

    lines = [
        "🧠 إشارة إعداد تداول فوري (Spot) على MEXC",
        "━━━━━━━━━━━━━━━━━━━━━━",
        f"الرمز: {decision.symbol}",
        f"التصنيف: {decision.action}",
        f"الحالة: {decision.state}",
        f"الوقت: {now}",
        f"سعر الإشارة: {decision.entry_price:.8f}",
        "",
        "التقييمات:",
        f"- النهائي: {score.final if score else 0:.1f}/100",
        f"- البنية: {score.structure if score else 0:.1f}/100",
        f"- التراكم: {score.accumulation if score else 0:.1f}/100",
        f"- الحجم: {score.volume if score else 0:.1f}/100",
        f"- الاختراق: {score.breakout if score else 0:.1f}/100",
        f"- القوة النسبية: {score.relative_strength if score else 0:.1f}/100",
        f"- السيولة: {score.liquidity if score else 0:.1f}/100",
        f"- هامش الصعود: {score.headroom if score else 0:.1f}/100",
        f"- العقوبات: {score.penalties if score else 0:.1f}",
        "",
        "الأسباب:",
    ]

    for reason in decision.reasons[:10]:
        lines.append(f"• {reason}")

    next_resistance = feat.get("next_resistance", float("nan"))
    try:
        next_resistance_value = float(next_resistance)
    except (TypeError, ValueError):
        next_resistance_value = float("nan")
    next_resistance_text = (f"{next_resistance_value:.8f}" if math.isfinite(next_resistance_value)
                            else "غير معروف (لم يتم العثور على مقاومة أعلى مؤكدة)")

    lines.extend(
        [
            "",
            "المستويات الرئيسية:",
            f"- المقاومة المستخدمة: {feat.get('resistance', 0.0):.8f}",
            f"- الدعم المستخدم: {feat.get('support', 0.0):.8f}",
            f"- مستوى الإبطال: {decision.invalidation_price:.8f}",
            f"- المقاومة التالية: {next_resistance_text}",
            f"- هامش الصعود: {feat.get('headroom_pct', 0.0):.2f}%",
            "",
            "الأهداف المحتملة (غير مضمونة):",
        ]
    )

    for name, value in decision.targets.items():
        lines.append(f"- {name}: {value:.8f}")

    if liquidity is not None:
        lines.extend(
            [
                "",
                "السيولة:",
                f"- فارق السعر (Spread): {liquidity.get('spread_pct', 0.0):.4f}%",
                f"- عمق الشراء 1%: ${liquidity.get('bid_depth_1pct_usd', 0.0):,.0f}",
                f"- عمق البيع 1%: ${liquidity.get('ask_depth_1pct_usd', 0.0):,.0f}",
                f"- الانزلاق السعري المقدر: {liquidity.get('est_slippage_pct', 0.0):.4f}%",
            ]
        )

    lines.extend(
        [
            "",
            "ملاحظة بخصوص المخاطر:",
            "- هذه ليست نصيحة مالية.",
            "- الأهداف هي سيناريوهات تحليلية وليست مضمونة.",
            "- تحليل التداول الفوري (Spot) فقط؛ بدون تنفيذ للأوامر.",
        ]
    )

    return "\n".join(lines)


def send_telegram(text: str, bot_token: str, chat_id: str) -> bool:
    """إرسال رسالة تليجرام. الأخطاء عامة ولا تسرب الرمز المميز (token)."""
    if not bot_token or not chat_id:
        print("[Telegram] بيانات الاعتماد مفقودة؛ تم تخطي الإرسال.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code != 200:
            print(f"[Telegram] فشل HTTP: {resp.status_code}")
            return False
        try:
            result = resp.json()
        except ValueError:
            print("[Telegram] استجابة JSON غير صالحة")
            return False
        if result.get("ok") is not True:
            print(f"[Telegram] رفضت واجهة برمجة التطبيقات (API) الرسالة: {result.get('description', 'خطأ غير معروف')}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[Telegram] فشل الطلب: {type(exc).__name__}")
        return False
