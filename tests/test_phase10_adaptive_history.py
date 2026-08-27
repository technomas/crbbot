import unittest

from data.models import Candle
from production.engine import ProductionAnalyzer


def candles(n, base=100.0):
    rows = []
    for i in range(n):
        close = base + i * 0.10
        rows.append(
            Candle(
                1_700_000_000_000 + i * 60_000,
                close - 0.05,
                close + 0.20,
                close - 0.20,
                close,
                1000 + i,
            )
        )
    return rows


class FakeAdaptiveClient:
    def __init__(self):
        self.data = {
            "15m": candles(100),
            "1h": candles(85),   # Regression case from production scan
            "4h": candles(55),
            "1d": candles(48),
            "1w": candles(20),
        }

    def klines(self, symbol, timeframe, limit=300, now_ms=None, closed=True):
        return self.data[timeframe][-limit:]

    def ticker_24h(self, symbol):
        return {
            "quoteVolume": "5000000",
            "lastPrice": str(self.data["15m"][-1].close),
            "bidPrice": str(self.data["15m"][-1].close - 0.01),
            "askPrice": str(self.data["15m"][-1].close + 0.01),
        }

    def spread_percent(self, symbol):
        return 0.05


class FakeContext:
    def fear_greed(self):
        return 55

    def btc_dominance(self):
        return 52.0


class TestAdaptiveHistory(unittest.TestCase):
    def test_85_one_hour_candles_are_accepted(self):
        analyzer = ProductionAnalyzer(
            client=FakeAdaptiveClient(),
            context=FakeContext(),
        )
        candles_out, history = analyzer._fetch("DGAIUSDT", 2_000_000_000_000)

        self.assertEqual(len(candles_out["1h"]), 85)
        self.assertEqual(history["profile"]["1h"], "FULL")
        self.assertEqual(history["profile"]["4h"], "FULL")
        self.assertNotIn("1h", history["missing"])

    def test_truly_short_intraday_history_is_marked_unavailable(self):
        client = FakeAdaptiveClient()
        client.data["1h"] = candles(19)
        analyzer = ProductionAnalyzer(client=client, context=FakeContext())

        candles_out, history = analyzer._fetch("NEWUSDT", 2_000_000_000_000)
        self.assertEqual(candles_out["1h"], [])
        self.assertEqual(history["profile"]["1h"], "UNAVAILABLE")
        self.assertIn("1h", history["missing"])


if __name__ == "__main__":
    unittest.main()
