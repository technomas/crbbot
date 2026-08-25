import unittest
from production.engine import ProductionAnalyzer
from strategy.mtf import analyze_multi_timeframe

class FakeClient:
    def klines(self, symbol, timeframe, limit=500, now_ms=None, closed=True):
        counts = {"15m": 120, "1h": 120, "4h": 60, "1d": 48, "1w": 12}
        return [object()] * counts[timeframe]

class TestAdaptiveHistory(unittest.TestCase):
    def test_new_listing_profile_accepts_short_daily_and_weekly_history(self):
        analyzer = ProductionAnalyzer(client=FakeClient())
        candles, profile = analyzer._fetch("PENGUUSDT", 0)
        self.assertEqual(profile["mode"], "ADAPTIVE_NEW_LISTING")
        self.assertEqual(profile["profile"]["1d"], "AVAILABLE")
        self.assertEqual(profile["profile"]["1w"], "UNAVAILABLE")
        self.assertEqual(len(candles["1w"]), 0)

    def test_adaptive_mtf_can_align_without_daily_weekly(self):
        from unittest.mock import patch
        from indicators.market_structure import MarketStructureResult

        def bullish(*args, **kwargs):
            return MarketStructureResult(trend="BULLISH", higher_high=True, higher_low=True)

        result_inputs = {
            "4H": {"highs":[1]*60,"lows":[1]*60,"closes":[1]*60,"volumes":[1]*60},
            "1H": {"highs":[1]*120,"lows":[1]*120,"closes":[1]*120,"volumes":[1]*120},
            "15M": {"highs":[1]*120,"lows":[1]*120,"closes":[1]*120,"volumes":[1]*120},
        }
        with patch("strategy.mtf.analyze_market_structure", side_effect=bullish):
            result = analyze_multi_timeframe(result_inputs)
        self.assertTrue(result.aligned_bullish)
        self.assertEqual(result.bullish_count, 3)
        self.assertNotIn("1D", result.analyses)
        self.assertNotIn("1W", result.analyses)

if __name__ == "__main__":
    unittest.main()
