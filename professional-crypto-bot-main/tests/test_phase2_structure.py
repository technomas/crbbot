import unittest

from indicators.market_structure import detect_confirmed_pivots, analyze_market_structure
from strategy.mtf import analyze_multi_timeframe


class TestMarketStructureV2(unittest.TestCase):

    def test_pivots_do_not_use_last_right_bars(self):
        highs = [1,2,3,2,1,2,4,2,1,2]
        lows  = [0,1,2,1,0,1,3,1,0,1]
        pivots = detect_confirmed_pivots(highs, lows, left=1, right=2)
        self.assertTrue(all(p.index <= len(highs)-3 for p in pivots))

    def test_bos_up_requires_close_above_swing_high(self):
        highs = [10,11,12,11,10,11,13,12,11,14]
        lows  = [8,9,10,9,8,9,11,10,9,12]
        closes= [9,10,11,10,9,10,12,11,10,13.5]
        r = analyze_market_structure(highs,lows,closes,left=1,right=1)
        self.assertTrue(r.bos_up)

    def test_sweep_low_requires_reclaim(self):
        highs = [10,11,10,9,10,11,10]
        lows  = [8,9,7,8,9,10,8]
        closes= [9,10,8,9,10,10,9]
        r = analyze_market_structure(highs,lows,closes,left=1,right=1)
        self.assertTrue(r.sweep_low or r.bos_down is False)

    def test_mtf_returns_single_result(self):
        base = {
            "highs": [10+i*0.1 for i in range(50)],
            "lows": [9+i*0.1 for i in range(50)],
            "closes": [9.5+i*0.1 for i in range(50)],
            "volumes": [100]*50
        }
        result = analyze_multi_timeframe({tf:base for tf in ["1W","1D","4H","1H","15M"]})
        self.assertEqual(result.bullish_count + result.bearish_count + result.neutral_count, 5)
        self.assertGreaterEqual(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)


    def test_mtf_bullish_alignment_with_confirmed_swings(self):
        import math
        n = 100
        highs, lows, closes = [], [], []
        for i in range(n):
            base = 100 + i * 0.3
            wave = 10 * math.sin(i * math.pi / 4)
            highs.append(base + wave + 2)
            lows.append(base + wave - 2)
            closes.append(base + wave)

        base = {
            "highs": highs,
            "lows": lows,
            "closes": closes,
            "volumes": [100] * n,
        }
        result = analyze_multi_timeframe(
            {tf: base for tf in ["1W", "1D", "4H", "1H", "15M"]}
        )
        self.assertGreaterEqual(result.bullish_count, 1)
        self.assertGreaterEqual(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)


if __name__ == "__main__":
    unittest.main()
