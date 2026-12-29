"""Telegram formatting and sending. Secrets never appear in logs or errors."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import requests

from scanner.config import Config
from scanner.models import Action, SignalDecision, SetupStage

STAGE_AR = {
    SetupStage.EARLY_ACCUMULATION: "تجميع مبكر (Early Accumulation)",
    SetupStage.EARLY_REVERSAL: "انعكاس مبكر (Early Reversal)",
    SetupStage.PRE_BREAKOUT: "قبل الاختراق (Pre-Breakout)",
    SetupStage.CONFIRMED_BREAKOUT: "اختراق مؤكد (Confirmed Breakout)",
    SetupStage.LATE_EXTENSION: "امتداد متأخر (Late Extension)",
    SetupStage.PUMP_RISK: "خطر ضخ/مطاردة (Pump Risk)",
    SetupStage.NO_SETUP: "لا يوجد إعداد (No Setup)",
}

REGIME_AR = {
    "STRONG_BULL": "صعودي قوي (Strong Bullish)",
    "BULL": "صعودي (Weak Bullish / Bull)",
    "SIDEWAYS": "عرضي (Sideways)",
    "BEAR": "هبوطي (Weak Bearish / Bear)",
    "STRONG_BEAR": "هبوطي قوي (Strong Bearish)",
    "UNKNOWN": "غير معروف (Unknown)",
}


def _price(value: float | None) -> str:
    if value is None:
        return "n/a"
    v = float(value)
    if v >= 1:
        return f"{v:,.6f}".rstrip("0").rstrip(".")
    if v >= 0.01:
        return f"{v:.8f}".rstrip("0").rstrip(".")
    return f"{v:.10f}".rstrip("0").rstrip(".")


def format_signal_message(decision: SignalDecision, feat: dict[str, Any], cfg: Config) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    is_buy = decision.action == Action.BUY
    if is_buy:
        header = "🟢 إشارة شراء مؤكدة — BUY SIGNAL"
    elif decision.action == Action.WATCHLIST:
        header = "👀 مراقبة فقط — WATCHLIST (ليست إشارة شراء)"
    else:
        header = "⚪ لا توجد صفقة — NO TRADE"
    plan = decision.plan
    align = decision.timeframe_alignment or {}
    biases = align.get("biases", {}) if isinstance(align, dict) else {}
    lines = [
        header,
        "━━━━━━━━━━━━━━━━━━━━━━",
        f"الرمز: {decision.symbol}",
        f"المرحلة: {STAGE_AR.get(decision.stage, decision.stage.value)}",
        f"التصنيف: {decision.grade.value} | الإجراء: {decision.action.value}",
        f"نظام السوق: {REGIME_AR.get(decision.regime.value, decision.regime.value)}",
        f"الوقت: {now} | شمعة 1H المغلقة: {feat.get('last_ts_1h', 'n/a')}",
        f"السعر المرجعي: {_price(feat.get('close'))}",
        "",
        f"النتيجة: {decision.score.final:.1f}/100 (ترتيب متعدد العوامل، وليس احتمال ربح)",
        f"عائلات الأدلة المستقلة (>=50): {decision.score.evidence_families}/6 | عوامل >=50: {decision.score.factors_above_50}/9",
    ]
    if plan:
        lines += [
            "",
            "خطة السيناريو (تحليلية فقط):",
            f"• سعر الدخول المقترح: {_price(plan.entry)}",
            f"• مستوى إبطال الإعداد (Stop): {_price(plan.invalidation)} (مسافة {plan.stop_distance / max(plan.entry, 1e-12) * 100:.2f}%)",
            f"• TP1: {_price(plan.targets.get('TP1'))} | TP2: {_price(plan.targets.get('TP2'))} | TP3: {_price(plan.targets.get('TP3'))}",
            f"• Risk/Reward صافي إلى TP1: {plan.rr_net_tp1:.2f} (بعد fees و slippage)",
        ]
    lines += [
        "",
        "توافق الأطر الزمنية:",
        f"• 1D={biases.get('1d')} | 4H={biases.get('4h')} | 1H={biases.get('1h')} | 15M={biases.get('15m')} | 5M={biases.get('5m')}",
    ]
    if align.get("conflict"):
        lines.append("• تحذير: تعارض بين اتجاه الأطر الزمنية")
    lines += ["", "الأسباب:"]
    lines += [f"• {r}" for r in decision.reasons[:7]]
    lines += ["", "أقوى العوامل:"]
    lines += [f"• {s}" for s in (decision.strengths[:3] or ["لا يوجد"])]
    lines += ["", "أضعف العوامل / ما ينقص الإعداد:"]
    lines += [f"• {w}" for w in (decision.weaknesses[:6] or ["لا يوجد"])]
    if decision.hard_gate_failures and is_buy:
        lines += ["", "بوابات لم تُستوفَ:"]
        lines += [f"• {g}" for g in decision.hard_gate_failures[:5]]

    liq = feat.get("liquidity")
    if liq:
        lines += ["", f"السيولة (لقطة لحظية، source={liq.get('source', 'unknown')}):"]
        lines.append(f"• Spread: {float(liq.get('spread_pct', 0)):.4f}% | Depth min: ${float(liq.get('depth_min_usd', 0)):,.0f} | Est. slippage: {float(liq.get('est_slippage_pct', 0)):.4f}%")
        if liq.get("source") == "orderbook":
            lines.append(f"• Imbalance: {float(liq.get('bid_ask_imbalance', 0) or 0):.3f} | Book age: {int(liq.get('book_age_ms', 0) or 0)} ms")
        else:
            lines.append("• ملاحظة: تقدير تاريخي من الشموع، وليس Order Book حقيقيًا")

    if decision.action == Action.WATCHLIST:
        lines += ["", "هذه رسالة مراقبة فقط. لا تُعتبر إشارة شراء حتى تُستوفى جميع البوابات."]
    lines += [
        "",
        "ملاحظات:",
        "• Signal score ليس احتمال نجاح؛ لا توجد معايرة احتمالية مستقلة.",
        "• أهداف الأسعار سيناريوهات وليست وعودًا.",
        "• تحليل Spot فقط، بدون تنفيذ أوامر. ليست نصيحة مالية.",
    ]
    text = "\n".join(lines)
    return text if len(text) <= 3900 else text[:3890] + "\n… (اقتُطع النص)"


def send_telegram(text: str, bot_token: str, chat_id: str, *, max_retries: int = 3,
                  timeout: float = 12.0, session: requests.Session | None = None) -> bool:
    """Send a Telegram message. Returns True only on HTTP 200 with JSON ok=true."""
    if not bot_token or not chat_id:
        print("[Telegram] Credentials missing; skipping broadcast.")
        return False
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    http = session or requests
    for attempt in range(max_retries + 1):
        try:
            resp = http.post(url, json=payload, timeout=timeout)
        except requests.RequestException as exc:
            if attempt < max_retries:
                time.sleep(0.8 * (2 ** attempt))
                continue
            print(f"[Telegram] Request failed: {type(exc).__name__}")
            return False
        if resp.status_code == 200:
            try:
                result = resp.json()
            except ValueError:
                print("[Telegram] Invalid JSON response")
                return False
            if result.get("ok") is True:
                return True
            print(f"[Telegram] API rejected message: {result.get('description', 'unknown error')}")
            return False
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            if attempt < max_retries:
                retry_after = None
                try:
                    retry_after = float(resp.headers.get("Retry-After", ""))
                except (TypeError, ValueError):
                    retry_after = None
                time.sleep(min(30.0, retry_after if retry_after and retry_after >= 0 else 0.8 * (2 ** attempt)))
                continue
        print(f"[Telegram] HTTP failure: {resp.status_code}")
        return False
    return False
