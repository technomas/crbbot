"""Telegram delivery. This bot broadcasts recommendations only; it never trades."""
from __future__ import annotations
import json, logging, os, urllib.parse, urllib.request
from reliability import retry

log = logging.getLogger(__name__)


def format_signal(signal):
    plan = signal.get("trade_plan") or signal
    symbol = signal.get("symbol", plan.get("symbol", "UNKNOWN"))
    return (
        f"🟢 SPOT BUY SETUP — {symbol}\n"
        f"Entry: {plan.get('entry')}\n"
        f"Stop loss: {plan.get('stop_loss')}\n"
        f"TP1 / TP2 / TP3: {plan.get('tp1')} / {plan.get('tp2')} / {plan.get('tp3')}\n"
        f"Score: {signal.get('score', '—')} | Confidence: {signal.get('confidence', '—')}\n\n"
        f"Why: {'; '.join(signal.get('reasons', [])[:6])}\n"
        "⚠️ Educational recommendation only. Spot only; no leverage or shorting."
    )


class TelegramNotifier:
    def __init__(self, token=None, chat_id=None, timeout=15):
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
        self.timeout = timeout

    @retry(attempts=3, base_delay=1, exceptions=(OSError,))
    def send(self, signal):
        if not self.token or not self.chat_id:
            raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
        payload = urllib.parse.urlencode({"chat_id": self.chat_id, "text": format_signal(signal)}).encode()
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        req = urllib.request.Request(url, data=payload, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            result = json.loads(response.read().decode())
        if not result.get("ok"):
            raise RuntimeError(f"Telegram rejected message: {result}")
        return result