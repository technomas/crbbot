
from __future__ import annotations

from dataclasses import dataclass

from telegram.delivery import TelegramDelivery, DeliveryResult


@dataclass
class SignalDeliveryService:
    """
    Connects Phase 7 approved results to Telegram.

    Crucial rule:
      Phase 7 owns signal acceptance/deduplication.
      Phase 8 owns transport only.

    A failed Telegram send does not generate a second market signal.
    """

    delivery: TelegramDelivery
    health: object | None=None

    def deliver(self, pipeline_result) -> DeliveryResult:
        if pipeline_result.status != "APPROVED":
            return DeliveryResult(False, error="Only APPROVED results can be delivered")

        result=self.delivery.send_signal(pipeline_result.signal)

        if result.sent and self.health:
            self.health.signal_sent()

        return result
