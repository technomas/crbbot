
from __future__ import annotations
import logging
import os

from exchange.mexc import MEXCPublicClient
from production.engine import ProductionAnalyzer
from runtime.pipeline import SignalPipeline
from runtime.signals import PersistentSignalRegistry
from runtime.health import HealthState
from telegram.client import TelegramClient
from telegram.config import TelegramEnv
from telegram.delivery import TelegramDelivery
from telegram.service import SignalDeliveryService

LOGGER = logging.getLogger("pro_crypto_bot")


class ProductionRuntime:
    def __init__(self, config, analyzer=None, health=None, delivery=None):
        self.config = config
        self.health = health or HealthState()

        if analyzer is None:
            client = MEXCPublicClient(
                timeout=config.request_timeout_seconds,
                attempts=int(os.getenv("MEXC_ATTEMPTS", "3")),
                base_delay=float(os.getenv("MEXC_BASE_DELAY", "0.5")),
                max_delay=float(os.getenv("MEXC_MAX_DELAY", "4")),
            )
            analyzer = ProductionAnalyzer(client=client)

        self.analyzer = analyzer

        state_path = os.getenv("SIGNAL_STATE_FILE", "state/signal_state.json")
        self.pipeline = SignalPipeline(
            data_feed=None,
            analyzer=self._analyze,
            signal_registry=PersistentSignalRegistry(
                state_path,
                config.dedup_ttl_seconds,
                config.cooldown_seconds,
            ),
            health=self.health,
        )

        self.delivery = delivery or SignalDeliveryService(
            TelegramDelivery(
                TelegramClient(
                    TelegramEnv.from_env().client_config(),
                    logger=LOGGER,
                ),
                logger=LOGGER,
            ),
            health=self.health,
        )

    def _analyze(self, symbol, market_unused):
        return self.analyzer.analyze(symbol)

    def scan_symbols(self, symbols):
        results = []

        for symbol in symbols:
            try:
                result = self.pipeline.scan_symbol(symbol, timeframes=(), limit=0)

                if result.status == "APPROVED":
                    delivery = self.delivery.deliver(result)

                    if delivery.sent:
                        self.pipeline.mark_sent(result.signal)
                        results.append(
                            (symbol, "APPROVED", True, None)
                        )
                    else:
                        # IMPORTANT: the registry remains PENDING, so the
                        # exact signal can be retried on the next scheduled run.
                        results.append(
                            (symbol, "APPROVED", False, delivery.error)
                        )
                else:
                    results.append(
                        (symbol, result.status, result.reason)
                    )

            except Exception as exc:
                LOGGER.exception("Scan failed for %s: %s", symbol, exc)
                results.append((symbol, "ERROR", str(exc)))

        return results


def configured_symbols(config):
    raw = os.getenv("SYMBOLS", "").strip()
    if not raw:
        raise ValueError(
            "SYMBOLS must be configured, e.g. BTCUSDT,ETHUSDT"
        )

    symbols = []
    for value in raw.split(","):
        symbol = value.strip().upper()
        if symbol and symbol not in symbols:
            symbols.append(symbol)

    return symbols[:config.max_symbols_per_scan]
