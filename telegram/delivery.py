
from __future__ import annotations

from dataclasses import dataclass
import logging

from telegram.client import TelegramClient
from telegram.formatter import format_signal


@dataclass(frozen=True)
class DeliveryResult:
    sent: bool
    message_id: int | None = None
    error: str | None = None


class TelegramDelivery:
    """
    Delivery boundary for Phase 8.

    It does not create signals and does not perform analysis. A signal reaches
    this layer only after Phase 7 approval/deduplication.
    """

    def __init__(self, client: TelegramClient, logger=None):
        self.client=client
        self.logger=logger or logging.getLogger(__name__)

    def send_signal(self, signal: dict) -> DeliveryResult:
        text=format_signal(signal)

        try:
            result=self.client.send_message(text)
            message_id=result.get("message_id") if isinstance(result,dict) else None
            return DeliveryResult(True, message_id=message_id)

        except Exception as exc:
            self.logger.exception("Telegram delivery failed")
            return DeliveryResult(False, error=str(exc))
