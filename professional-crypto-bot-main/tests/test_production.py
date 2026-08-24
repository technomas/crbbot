import os
import tempfile
import unittest

from health import check_health
from reliability import CircuitBreaker, CircuitOpenError, SignalStore
from telegram_bot import format_signal


SIGNAL = {
    "symbol": "TESTUSDT", "approved": True, "score": 84, "confidence": .8,
    "reasons": ["bullish structure"],
    "trade_plan": {"entry": 10, "stop_loss": 9, "tp1": 12, "tp2": 13, "tp3": 14},
}


class TestProductionSafety(unittest.TestCase):
    def test_persistent_deduplication(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "signals.json")
            SignalStore(state_path=path).mark_sent(SIGNAL)
            self.assertTrue(SignalStore(state_path=path).already_sent(SIGNAL))

    def test_circuit_breaker_opens(self):
        breaker = CircuitBreaker(failure_threshold=2)
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                breaker.call(lambda: (_ for _ in ()).throw(RuntimeError()))
        with self.assertRaises(CircuitOpenError):
            breaker.call(lambda: None)

    def test_message_is_spot_only(self):
        text = format_signal(SIGNAL)
        self.assertIn("SPOT BUY", text)
        self.assertIn("no leverage or shorting", text)

    def test_health_requires_telegram_configuration(self):
        status = check_health(object(), type("N", (), {"token": None, "chat_id": None})())
        self.assertFalse(status.ok)


if __name__ == "__main__":
    unittest.main()