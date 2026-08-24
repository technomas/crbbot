
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from urllib import parse, request, error

from telegram.errors import TelegramPermanentError, TelegramTransientError


@dataclass(frozen=True)
class TelegramConfig:
    bot_token: str
    chat_id: str
    timeout_seconds: int = 10
    attempts: int = 3
    base_delay: float = 0.8
    max_delay: float = 8.0


class TelegramClient:
    """
    Minimal dependency-free Telegram Bot API client.

    Uses only the standard library so the project remains easy to deploy on
    GitHub Actions and lightweight Python environments.
    """

    def __init__(self, config: TelegramConfig, opener=request.urlopen, sleeper=time.sleep,
                 logger=None):
        if not config.bot_token:
            raise ValueError("Telegram bot token is required")
        if not config.chat_id:
            raise ValueError("Telegram chat_id is required")

        self.config = config
        self.opener = opener
        self.sleep = sleeper
        self.logger = logger or logging.getLogger(__name__)

    @property
    def base_url(self):
        return f"https://api.telegram.org/bot{self.config.bot_token}"

    def _post(self, method: str, payload: dict):
        body = parse.urlencode(payload).encode("utf-8")
        url = f"{self.base_url}/{method}"

        try:
            req = request.Request(
                url,
                data=body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with self.opener(req, timeout=self.config.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
                data = json.loads(raw)

        except error.HTTPError as exc:
            # Telegram 429/5xx are transient; most 4xx are configuration/input errors.
            if exc.code == 429 or exc.code >= 500:
                raise TelegramTransientError(f"Telegram HTTP {exc.code}") from exc
            raise TelegramPermanentError(f"Telegram HTTP {exc.code}") from exc
        except (error.URLError, TimeoutError, OSError) as exc:
            raise TelegramTransientError(str(exc)) from exc
        except (ValueError, json.JSONDecodeError) as exc:
            raise TelegramTransientError("Invalid Telegram response") from exc

        if not data.get("ok"):
            error_code = data.get("error_code")
            description = data.get("description", "Telegram API error")

            if error_code == 429 or (error_code is not None and error_code >= 500):
                raise TelegramTransientError(description)

            raise TelegramPermanentError(description)

        return data["result"]

    def send_message(self, text: str, parse_mode: str = "HTML",
                     disable_web_page_preview: bool = True):
        if not text or not text.strip():
            raise ValueError("Telegram message cannot be empty")

        payload = {
            "chat_id": self.config.chat_id,
            "text": text,
            "disable_web_page_preview": "true" if disable_web_page_preview else "false",
        }

        if parse_mode:
            payload["parse_mode"] = parse_mode

        last_error = None

        for attempt in range(self.config.attempts):
            try:
                return self._post("sendMessage", payload)
            except TelegramPermanentError:
                raise
            except TelegramTransientError as exc:
                last_error = exc
                if attempt >= self.config.attempts - 1:
                    raise

                delay = min(
                    self.config.max_delay,
                    self.config.base_delay * (2 ** attempt)
                )
                self.sleep(delay)

        raise TelegramTransientError(str(last_error))

    def get_me(self):
        return self._post("getMe", {})
