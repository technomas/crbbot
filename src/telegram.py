"""
Telegram formatting and sending.

No secrets are printed in error messages.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

import requests

from src.scoring import SignalDecision


def _fmt_optional_price(value: Any) -> str:
    try:
        number = float(value)
        if number > 0 and number == number and abs(number) != float("inf"):
            return f"{number:.8f}"
    except (TypeError, ValueError):
        pass
    return "not identified"


def _fmt_optional_pct(value: Any) -> str:
    try:
        number = float(value)
        if number == number and abs(number) != float("inf"):
            return f"{number:.2f}%"
    except (TypeError, ValueError):
        pass
    return "unknown"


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
        f"Generated at UTC: {now}",
        f"Closed 1h candle opened at: {feat.get('signal_candle_open_time', 'unknown')}",
        f"Closed 1h candle closed at: {feat.get('signal_candle_close_time', 'unknown')}",
        f"Closed-candle reference price: {decision.entry_price:.8f}",
        f"Latest ticker price at scan: {_fmt_optional_price(feat.get('ticker_last_price'))}",
        "",
        "Scores:",
        f"- Final: {score.final if score else 0:.2f}/100",
        f"- Structure: {score.structure if score else 0:.2f}/100",
        f"- Accumulation: {score.accumulation if score else 0:.2f}/100",
        f"- Volume: {score.volume if score else 0:.2f}/100",
        f"- Breakout: {score.breakout if score else 0:.2f}/100",
        f"- Relative strength: {score.relative_strength if score else 0:.2f}/100",
        f"- Liquidity: {score.liquidity if score else 0:.2f}/100",
        f"- Headroom: {score.headroom if score else 0:.2f}/100",
        f"- Penalties: {score.penalties if score else 0:.2f}",
        "",
        "Reasons:",
    ]

    for reason in decision.reasons[:10]:
        lines.append(f"• {reason}")

    lines.extend(
        [
            "",
            "Key levels:",
            f"- Prior-range high / breakout threshold: {_fmt_optional_price(feat.get('resistance'))}",
            f"- Recent support low: {_fmt_optional_price(feat.get('support'))}",
            f"- Invalidation: {decision.invalidation_price:.8f}",
            f"- Nearest overhead resistance: {_fmt_optional_price(feat.get('next_resistance'))}",
            f"- Room to overhead resistance: {_fmt_optional_pct(feat.get('headroom_pct'))}",
            f"- Drawdown from prior-range high ({feat.get('range_history_bars', 'unknown')} closed 1h bars): {_fmt_optional_pct(feat.get('drawdown_from_lookback_high_pct'))}",
            "",
            "Potential targets (not guaranteed):",
        ]
    )

    overhead = feat.get("next_resistance")
    try:
        overhead = float(overhead) if overhead is not None else None
    except (TypeError, ValueError):
        overhead = None
    for name, value in decision.targets.items():
        condition = ""
        if overhead is not None and overhead > decision.entry_price and value > overhead:
            condition = " (conditional on breaking and holding above overhead resistance)"
        elif name.startswith("scenario_+"):
            condition = " (hypothetical scenario; not a forecast)"
        lines.append(f"- {name}: {value:.8f}{condition}")

    if liquidity is not None:
        lines.extend(
            [
                "",
                "Liquidity:",
                f"- Spread: {liquidity.get('spread_pct', 0.0):.4f}%",
                f"- Bid depth 1%: ~{liquidity.get('bid_depth_1pct_usd', 0.0):,.0f} USDT quote-value",
                f"- Ask depth 1%: ~{liquidity.get('ask_depth_1pct_usd', 0.0):,.0f} USDT quote-value",
                f"- Estimated slippage for ~{liquidity.get('slippage_notional_usd', 1000.0):,.0f} USDT quote-notional: {liquidity.get('est_slippage_pct', 0.0):.4f}%",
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
        if not isinstance(result, dict) or result.get("ok") is not True:
            description = result.get("description", "unknown error") if isinstance(result, dict) else "unexpected JSON shape"
            print(f"[Telegram] API rejected message: {description}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[Telegram] Request failed: {type(exc).__name__}")
        return False