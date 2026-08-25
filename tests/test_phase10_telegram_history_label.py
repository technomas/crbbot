import unittest
from telegram.formatter import format_signal

class TestTelegramHistoryLabel(unittest.TestCase):
    def test_adaptive_label(self):
        text = format_signal({
            "symbol": "PENGUUSDT", "score": 88, "confidence": 76, "grade": "A",
            "market_regime": "BULLISH",
            "history_profile": {"mode": "ADAPTIVE_NEW_LISTING"},
            "trade_plan": {"direction": "LONG", "entry": 1, "stop_loss": .9, "tp1": 1.2, "tp2": 1.4, "tp3": 1.6}
        })
        self.assertIn("NEW-LISTING / ADAPTIVE", text)

if __name__ == "__main__": unittest.main()
