"""
Telegram formatting and sending.

No secrets are printed in error messages.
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
    """Format signal message."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    score = decision.score

    lines = [
        "🧠 MEXC Spot Setup Signal",
        "━━━━━━━━━━━━━━━━━━━━━━",
        f"Symbol: {decision.symbol}",
        f"Classification: {decision.action}",
        f"State: {decision.state}",
        f"Time: {now}",
        f"Signal price: {decision.entry_price:.8f}",
        "",
        "Scores:",
        f"- Final: {score.final if score else 0:.1f}/100",
        f"- Structure: {score.structure if score else 0:.1f}/100",
        f"- Accumulation: {score.accumulation if score else 0:.1f}/100",
        f"- Volume: {score.volume if score else 0:.1f}/100",
        f"- Breakout: {score.breakout if score else 0:.1f}/100",
        f"- Relative strength: {score.relative_strength if score else 0:.1f}/100",
        f"- Liquidity: {score.liquidity if score else 0:.1f}/100",
        f"- Headroom: {score.headroom if score else 0:.1f}/100",
        f"- Penalties: {score.penalties if score else 0:.1f}",
        "",
        "Reasons:",
    ]

    for reason in decision.reasons[:10]:
        lines.append(f"• {reason}")

    next_resistance = feat.get("next_resistance", float("nan"))
    try:
        next_resistance_value = float(next_resistance)
    except (TypeError, ValueError):
        next_resistance_value = float("nan")
    next_resistance_text = (f"{next_resistance_value:.8f}" if math.isfinite(next_resistance_value)
                            else "Unknown (no verified higher resistance found)")

    lines.extend(
        [
            "",
            "Key levels:",
            f"- Resistance used: {feat.get('resistance', 0.0):.8f}",
            f"- Support used: {feat.get('support', 0.0):.8f}",
            f"- Invalidation: {decision.invalidation_price:.8f}",
            f"- Next resistance: {next_resistance_text}",
            f"- Headroom: {feat.get('headroom_pct', 0.0):.2f}%",
            "",
            "Potential targets (not guaranteed):",
        ]
    )

    for name, value in decision.targets.items():
        lines.append(f"- {name}: {value:.8f}")

    if liquidity is not None:
        lines.extend(
            [
                "",
                "Liquidity:",
                f"- Spread: {liquidity.get('spread_pct', 0.0):.4f}%",
                f"- Bid depth 1%: ${liquidity.get('bid_depth_1pct_usd', 0.0):,.0f}",
                f"- Ask depth 1%: ${liquidity.get('ask_depth_1pct_usd', 0.0):,.0f}",
                f"- Estimated slippage: {liquidity.get('est_slippage_pct', 0.0):.4f}%",
            ]
        )

    lines.extend(
        [
            "",
            "Risk note:",
            "- This is not financial advice.",
            "- Targets are structural scenarios, not guarantees.",
            "- Spot analysis only; no order execution.",
        ]
    )

    return "\n".join(lines)


def send_telegram(text: str, bot_token: str, chat_id: str) -> bool:
    """Send Telegram message. Errors are generic and do not leak token."""
    if not bot_token or not chat_id:
        print("[Telegram] Credentials missing; skipping broadcast.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code != 200:
            print(f"[Telegram] HTTP failure: {resp.status_code}")
            return False
        try:
            result = resp.json()
        except ValueError:
            print("[Telegram] Invalid JSON response")
            return False
        if result.get("ok") is not True:
            print(f"[Telegram] API rejected message: {result.get('description', 'unknown error')}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[Telegram] Request failed: {type(exc).__name__}")
        return False