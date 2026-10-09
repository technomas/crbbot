"""
Unit tests for Pivot Engine and Bottom Detection mechanics.
"""

import unittest
import pandas as pd
from src.strategy.pivot_engine import PivotEngine, PivotTrend
from src.strategy.bottom_detector import BottomDetector, VolatilityType


class TestPivotsAndBottoms(unittest.TestCase):
    """Test suite for Phase 2 quantitative engines."""

    def test_cpr_calculation_accuracy(self):
        engine = PivotEngine(max_allowed_distance_pct=14.0)
        # Bar: High=0.070, Low=0.060, Close=0.065
        pp, upper, lower = engine.calculate_cpr(high=0.070, low=0.060, close=0.065)
        self.assertAlmostEqual(pp, 0.065, places=5)
        self.assertAlmostEqual(upper, 0.065, places=5)
        self.assertAlmostEqual(lower, 0.065, places=5)

    def test_price_above_pivot_zone(self):
        engine = PivotEngine(max_allowed_distance_pct=14.0)
        df_bars = pd.DataFrame([
            {"high": 0.068, "low": 0.058, "close": 0.062},
            {"high": 0.070, "low": 0.060, "close": 0.065},
        ])
        result = engine.evaluate_price_location(df_bars, current_price=0.072350)
        self.assertEqual(result.trend, PivotTrend.BULLISH_ABOVE)
        self.assertTrue(result.is_buy_eligible)
        self.assertGreater(result.distance_pct, 10.0)

    def test_price_below_pivot_rejected(self):
        engine = PivotEngine(max_allowed_distance_pct=14.0)
        df_bars = pd.DataFrame([
            {"high": 0.070, "low": 0.060, "close": 0.065},
            {"high": 0.070, "low": 0.060, "close": 0.065},
        ])
        result = engine.evaluate_price_location(df_bars, current_price=0.055000)
        self.assertEqual(result.trend, PivotTrend.BEARISH_BELOW)
        self.assertFalse(result.is_buy_eligible)

    def test_bottom_detection_capitulation_and_volatility(self):
        detector = BottomDetector(min_drop_pct=20.0)
        
        # إنشاء 50 شمعة تحاكي هبوطاً بنسبة 30% ثم تماسكاً
        candles = []
        price = 0.100  # القمة
        for i in range(50):
            if i < 20:
                price *= 0.98  # هبوط
            else:
                price = 0.070 + (i % 3) * 0.0005  # تماسك عند القاع
            candles.append({
                "high": price * 1.01,
                "low": price * 0.99,
                "close": price,
                "open": price,
                "volume": 1000
            })
        df_15m = pd.DataFrame(candles)

        result = detector.analyze_bottom(df_15m, current_price=0.072350)
        self.assertTrue(result.is_bottom_valid)
        self.assertGreaterEqual(result.drop_from_high_pct, 20.0)
        self.assertIn(result.volatility_type, [VolatilityType.HIGH, VolatilityType.MEDIUM, VolatilityType.LOW])


if __name__ == "__main__":
    unittest.main()