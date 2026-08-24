
from __future__ import annotations

from dataclasses import dataclass
import os

from telegram.client import TelegramConfig


@dataclass(frozen=True)
class TelegramEnv:
    token: str
    chat_id: str
    timeout_seconds: int=10
    attempts: int=3

    @classmethod
    def from_env(cls):
        token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
        chat_id=os.getenv("TELEGRAM_CHAT_ID","").strip()

        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN is not configured")
        if not chat_id:
            raise ValueError("TELEGRAM_CHAT_ID is not configured")

        return cls(
            token=token,
            chat_id=chat_id,
            timeout_seconds=int(os.getenv("TELEGRAM_TIMEOUT_SECONDS","10")),
            attempts=int(os.getenv("TELEGRAM_ATTEMPTS","3")),
        )

    def client_config(self):
        return TelegramConfig(
            bot_token=self.token,
            chat_id=self.chat_id,
            timeout_seconds=self.timeout_seconds,
            attempts=self.attempts,
        )
