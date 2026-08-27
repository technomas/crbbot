
from __future__ import annotations

from html import escape


def _num(value, digits=8):
    try:
        value=float(value)
    except (TypeError, ValueError):
        return "N/A"

    if abs(value) >= 1000:
        return f"{value:,.2f}"
    if abs(value) >= 1:
        return f"{value:.4f}".rstrip("0").rstrip(".")
    return f"{value:.{digits}f}".rstrip("0").rstrip(".")


def format_signal(signal: dict) -> str:
    """
    Stable Telegram representation.

    Expected signal shape:
      symbol, score, confidence, grade, market_regime, reasons,
      trade_plan={direction, entry, stop_loss, tp1, tp2, tp3, ...}
    """

    symbol=escape(str(signal.get("symbol", "UNKNOWN")))
    score=signal.get("score", signal.get("scoring", "N/A"))
    confidence=signal.get("confidence", "N/A")
    grade=escape(str(signal.get("grade", "N/A")))
    regime=escape(str(signal.get("market_regime", "N/A")))
    history=signal.get("history_profile") or {}
    tier=str(signal.get("signal_tier", "STANDARD")).upper()
    size_mult=signal.get("position_size_multiplier", 1.0)
    history_mode=str(history.get("mode", "FULL_HISTORY")).upper() if isinstance(history, dict) else "FULL_HISTORY"
    history_label = "🔥 NEW-LISTING / ADAPTIVE" if history_mode == "ADAPTIVE_NEW_LISTING" else "✅ FULL HISTORY"

    plan=signal.get("trade_plan") or signal
    direction=escape(str(plan.get("direction", "LONG")))

    entry=_num(plan.get("entry"))
    stop=_num(plan.get("stop_loss"))
    tp1=_num(plan.get("tp1"))
    tp2=_num(plan.get("tp2"))
    tp3=_num(plan.get("tp3"))

    rr1=plan.get("rr1", plan.get("rr_tp1", "N/A"))
    rr2=plan.get("rr2", plan.get("rr_tp2", "N/A"))
    rr3=plan.get("rr3", plan.get("rr_tp3", "N/A"))

    reasons=signal.get("reasons") or []
    if isinstance(reasons, str):
        reasons=[reasons]

    reason_lines="\n".join(
        f"• {escape(str(reason))}" for reason in reasons[:6]
    ) or "• No detailed reasons provided"

    return (
        "🚨 <b>SPOT BUY SIGNAL</b>\n\n"
        f"🪙 <b>Symbol:</b> {symbol}\n"
        f"📊 <b>Score:</b> {escape(str(score))}/100\n"
        f"🎯 <b>Confidence:</b> {escape(str(confidence))}%\n"
        f"🏆 <b>Grade:</b> {grade}\n"
        f"📈 <b>Regime:</b> {regime}\n"
        f"🗂️ <b>History:</b> {escape(history_label)}\n"
        f"🏷️ <b>Signal Tier:</b> {escape(tier)}\n"
        f"📦 <b>Position Size:</b> {escape(str(round(float(size_mult)*100)))}%\n"
        f"↕️ <b>Direction:</b> {direction}\n\n"
        "💰 <b>TRADE PLAN</b>\n"
        f"Entry: <code>{entry}</code>\n"
        f"Stop Loss: <code>{stop}</code>\n"
        f"TP1: <code>{tp1}</code>  | R:R {escape(str(rr1))}\n"
        f"TP2: <code>{tp2}</code>  | R:R {escape(str(rr2))}\n"
        f"TP3: <code>{tp3}</code>  | R:R {escape(str(rr3))}\n\n"
        "🧠 <b>KEY REASONS</b>\n"
        f"{reason_lines}\n\n"
        "⚠️ <i>Spot signal only. Not financial advice.</i>"
    )
