from __future__ import annotations
import logging
import os

from exchange.mexc import MEXCPublicClient
from production.engine import ProductionAnalyzer
from production.dynamic_scanner import DynamicMarketScanner
from runtime.pipeline import SignalPipeline
from runtime.signals import PersistentSignalRegistry
from runtime.health import HealthState
from telegram.client import TelegramClient
from telegram.config import TelegramEnv
from telegram.delivery import TelegramDelivery
from telegram.service import SignalDeliveryService

LOGGER = logging.getLogger("pro_crypto_bot")


class ProductionRuntime:
    # Tier 2 is a discovery/approval bridge, not a replacement for risk
    # controls. It still requires a valid plan and bullish MTF alignment.
    # Tier 2 intentionally widens the final score gate, but never relaxes
    # bullish MTF, data quality, or trade-plan validity. Position size is 50%.
    EARLY_MIN_SCORE = 70.0
    EARLY_MIN_CONFIDENCE = 55.0
    EARLY_MIN_ACCUMULATION_SCORE = 45.0

    def __init__(self, config, analyzer=None, health=None, delivery=None, scanner=None):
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
        self.client = getattr(analyzer, "client", None)
        self.scanner = scanner or DynamicMarketScanner(
            self.client,
            min_quote_volume=config.min_quote_volume,
            min_discovery_quote_volume=config.min_discovery_quote_volume,
            liquidity_universe=config.liquidity_universe,
            fast_candidates=config.fast_candidates,
            final_candidates=config.final_candidates,
            fast_candle_limit=config.fast_candle_limit,
            min_fast_score=config.min_fast_score,
            max_spread_pct=config.max_spread_pct,
            blacklist=config.market_blacklist,
        )
        state_path = os.getenv("SIGNAL_STATE_FILE", "state/signal_state.json")
        self.pipeline = SignalPipeline(
            data_feed=None,
            analyzer=self._analyze,
            signal_registry=PersistentSignalRegistry(
                state_path, config.dedup_ttl_seconds, config.cooldown_seconds
            ),
            health=self.health,
        )
        self.delivery = delivery or SignalDeliveryService(
            TelegramDelivery(
                TelegramClient(TelegramEnv.from_env().client_config(), logger=LOGGER),
                logger=LOGGER,
            ), health=self.health,
        )
        self._candidate_context = {}

    def _analyze(self, symbol, market_unused):
        result = self.analyzer.analyze(symbol)
        candidate = self._candidate_context.get(symbol)
        if (
            result is not None
            and candidate is not None
            and candidate.signal_tier == "EARLY_SPECULATIVE"
            and not result.approved
            and result.score >= self.EARLY_MIN_SCORE
            and result.confidence >= self.EARLY_MIN_CONFIDENCE
            and result.data_quality >= 0.80
            and float(getattr(candidate, "accumulation_score", 0.0) or 0.0) >= self.EARLY_MIN_ACCUMULATION_SCORE
            and (result.trade_plan or {}).get("valid", False)
            and not any(
                warning.startswith("Mandatory gate:")
                for warning in (result.warnings or [])
            )
        ):
            result.approved = True
            result.decision = "APPROVED"
            result.reasons.insert(
                0,
                "Tier 2 early-speculative approval: reduced size; "
                "volume/proximity setup passed deep risk gates",
            )
        return result

    def _deliver_results(self, symbols):
        results = []
        for symbol in symbols:
            try:
                result = self.pipeline.scan_symbol(symbol, timeframes=(), limit=0)
                if result.status == "APPROVED":
                    delivery = self.delivery.deliver(result)
                    if delivery.sent:
                        self.pipeline.mark_sent(result.signal)
                        results.append((symbol, "APPROVED", True, None))
                    else:
                        results.append((symbol, "APPROVED", False, delivery.error))
                else:
                    results.append((symbol, result.status, result.reason))
            except Exception as exc:
                LOGGER.exception("Scan failed for %s: %s", symbol, exc)
                results.append((symbol, "ERROR", str(exc)))
        return results

    def scan_symbols(self, symbols):
        return self._deliver_results(symbols[: self.config.max_symbols_per_scan])

    def scan_dynamic(self):
        self._candidate_context = {}
        candidates = self.scanner.discover()
        if not candidates:
            LOGGER.info("Dynamic scanner found no viable candidates")
            return []

        # Deep analysis uses the existing MTF/scoring/risk engine. We do this
        # for the fast-ranked pool, then only send the strongest approved
        # signals, up to FINAL_CANDIDATES.
        deep_symbols = [c.symbol for c in candidates]
        candidate_by_symbol = {c.symbol: c for c in candidates}
        self._candidate_context = candidate_by_symbol
        deep_results = []
        approved = []
        for symbol in deep_symbols:
            try:
                result = self.pipeline.scan_symbol(symbol, timeframes=(), limit=0)
                # Preserve discovery context for delivery/auditability. This
                # does not alter the deep score, MTF gate, or risk-plan validity.
                candidate = candidate_by_symbol[symbol]
                if result.signal is not None:
                    result.signal["signal_tier"] = candidate.signal_tier
                    result.signal["position_size_multiplier"] = (
                        candidate.position_size_multiplier
                    )
                    result.signal["scanner_fast_score"] = candidate.fast_score
                    result.signal["scanner_volume_ratio"] = candidate.volume_ratio
                    result.signal["scanner_volume_trend_ratio"] = candidate.volume_trend_ratio
                    result.signal["scanner_accumulation_score"] = candidate.accumulation_score
                    result.signal["scanner_breakout_proximity_pct"] = (
                        candidate.breakout_proximity_pct
                    )
                    result.signal["scanner_consolidation_ratio"] = (
                        candidate.consolidation_ratio
                    )
                    result.signal.setdefault("trade_plan", {})[
                        "position_size_multiplier"
                    ] = candidate.position_size_multiplier
                deep_results.append((symbol, result))
                if result.status == "APPROVED":
                    approved.append(result)
            except Exception as exc:
                LOGGER.exception("Deep scan failed for %s: %s", symbol, exc)
                deep_results.append((symbol, None))

        approved.sort(
            key=lambda r: float((r.signal or {}).get("score", 0) or 0), reverse=True
        )
        selected = approved[: self.config.final_candidates]
        selected_ids = {r.symbol for r in selected}

        results = []
        for symbol, result in deep_results:
            if result is None:
                results.append((symbol, "ERROR", "deep scan exception"))
                continue
            if result.status != "APPROVED":
                results.append((symbol, result.status, result.reason))
                continue
            if symbol not in selected_ids:
                # The signal was reserved by the pipeline; release it because
                # it was not among the final ranked opportunities this run.
                self.pipeline.registry.release(result.signal)
                results.append((symbol, "RANKED_OUT", "approved but outside final candidate set"))
                continue
            delivery = self.delivery.deliver(result)
            if delivery.sent:
                self.pipeline.mark_sent(result.signal)
                results.append((symbol, "APPROVED", True, None))
            else:
                results.append((symbol, "APPROVED", False, delivery.error))
        self._candidate_context = {}
        return results


def configured_symbols(config):
    raw = os.getenv("SYMBOLS", "").strip()
    if not raw:
        raise ValueError("SYMBOLS must be configured for manual scan mode")
    symbols = []
    for value in raw.split(","):
        symbol = value.strip().upper()
        if symbol and symbol not in symbols:
            symbols.append(symbol)
    return symbols[: config.max_symbols_per_scan]
