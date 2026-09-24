import httpx
from src.models import SignalResult, SignalLevel
from src.config import settings
from src.logger import logger
from typing import Optional

class TelegramService:
    def __init__(self):
        self.bot_token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.client = httpx.AsyncClient(timeout=30.0)

    def _format_signal(self, signal: SignalResult) -> str:
        """Formats the signal into a clean Telegram message."""
        if signal.level == SignalLevel.NO_SIGNAL:
            return ""

        trade = signal.trade_setup
        lines = [
            "🚨 *MEXC SPOT SIGNAL*",
            "",
            f"*Symbol:* `{signal.symbol}`",
            f"*Setup:* {signal.setup_type}",
            "",
        ]

        if trade:
            lines.extend([
                f"*Entry:* {trade.entry_zone_low:.6f} – {trade.entry_zone_high:.6f}",
                f"*Stop Loss:* {trade.stop_loss:.6f}",
                "",
                f"*TP1:* {trade.tp1:.6f}",
                f"*TP2:* {trade.tp2:.6f}",
                f"*TP3:* {trade.tp3:.6f}",
                "",
                f"*R/R:* {trade.risk_reward_ratio:.2f}",
            ])

        lines.extend([
            f"*Score:* {signal.score:.0f}/100",
            "",
            "*Reasons:*",
        ])
        for reason in signal.reasons[:5]:
            lines.append(f"• {reason}")

        if signal.risks:
            lines.append("")
            lines.append("*Risks:*")
            for risk in signal.risks[:3]:
                lines.append(f"• {risk}")

        lines.extend([
            "",
            f"*Signal Level:* {signal.level.value}",
            "",
            "⚠️ SPOT analysis only — no automatic execution.",
        ])

        return "\n".join(lines)

    async def send_signal(self, signal: SignalResult) -> bool:
        """Sends signal to Telegram. Returns True on success."""
        if not self.bot_token or not self.chat_id:
            logger.warning("[TELEGRAM] Bot token or chat ID not configured. Skipping.")
            return False

        message = self._format_signal(signal)
        if not message:
            return False

        try:
            response = await self.client.post(
                f"{self.base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": True,
                }
            )
            response.raise_for_status()
            logger.info(f"[TELEGRAM] Signal sent successfully for {signal.symbol}")
            return True

        except httpx.HTTPError as e:
            logger.error(f"[TELEGRAM] Failed to send signal: {e}")
            return False

    async def send_debug_message(self, message: str) -> bool:
        """Sends a debug/info message to Telegram."""
        if not self.bot_token or not self.chat_id:
            return False

        try:
            response = await self.client.post(
                f"{self.base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": f"🔧 *Debug:*\n{message}",
                    "parse_mode": "Markdown",
                }
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"[TELEGRAM] Failed to send debug message: {e}")
            return False

    async def close(self):
        await self.client.aclose()
