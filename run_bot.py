"""Cron/GitHub Actions entrypoint."""
from __future__ import annotations
import logging, os
from reliability import CircuitBreaker, SignalStore
from telegram_bot import TelegramNotifier
from integration.pipeline import SignalPipeline

log = logging.getLogger("crypto_bot")


def run_once(pipeline, symbols, notifier, store):
    sent = []
    breaker = CircuitBreaker()
    for symbol in symbols:
        try:
            result = breaker.call(pipeline.analyze_symbol, symbol)
            signal = result.to_dict() if hasattr(result, "to_dict") else result
            if not signal or not signal.get("approved"):
                continue
            signal["symbol"] = signal.get("symbol", symbol)
            if store.already_sent(signal):
                log.info("duplicate suppressed: %s", symbol)
                continue
            breaker.call(notifier.send, signal)
            store.mark_sent(signal)
            sent.append(symbol)
        except Exception:
            log.exception("analysis/delivery failed for %s", symbol)
    return sent


def main():
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    symbols = [s.strip().upper() for s in os.getenv(
        "SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT"
    ).split(",") if s.strip()]
    store = SignalStore(
        cooldown_seconds=int(os.getenv("SIGNAL_COOLDOWN_SECONDS", "3600")),
        state_path=os.getenv("SIGNAL_STATE_PATH", ".signal-state.json"),
    )
    notifier = TelegramNotifier()
    sent = run_once(SignalPipeline(), symbols, notifier, store)
    log.info("scan complete: %d signals sent", len(sent))


if __name__ == "__main__":
    main()