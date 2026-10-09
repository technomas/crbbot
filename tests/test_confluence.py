"""
Unit tests for the 3-Engine Confluence Matrix and 2-of-3 rule.
"""

import unittest
import pandas as pd

from src.strategy.confluence_engine import ConfluenceEngine, ConfluenceStatus
from src.strategy.pivot_engine import PivotAnalysisResult, PivotTrend
from src.data.mexc_client import OrderBookWallResult


class TestConfluenceEngine(unittest.TestCase):
    """Test suite for Confluence Matrix decisions."""

    def setUp(self):
        self.engine = ConfluenceEngine()

        # تجهيز 30 شمعة مع تسارع فوليوم و RSI معتدل
        candles = []
        for i in range(30):
            vol = 100.0 if i < 29 else 300.0  # الشمعة الأخيرة فيها تسارع فوليوم x3
            candles.append({
                "open": 0.070,
                "high": 0.073,
                "low": 0.069,  # ذيل سفلي
                "close": 0.0725,
                "volume": vol
            })
        self.df_valid = pd.DataFrame(candles)

        self.mock_pivot_above = PivotAnalysisResult(
            pivot_price=0.065,
            pivot_high=0.067,
            pivot_low=0.064,
            current_price=0.0725,
            distance_pct=11.5,
            trend=PivotTrend.BULLISH_ABOVE,
            is_buy_eligible=True
        )

        self.mock_pivot_bearish = PivotAnalysisResult(
            pivot_price=0.075,
            pivot_high=0.077,
            pivot_low=0.073,
            current_price=0.070,
            distance_pct=-6.6,
            trend=PivotTrend.BEARISH_BELOW,
            is_buy_eligible=False
        )

    def test_two_engines_qualify_with_88_percent(self):
        """When 2 engines fire (e.g. Liquidity + Momentum), signal is APPROVED with 88% confidence."""
        ob_wall = OrderBookWallResult(
            symbol="VELVET/USDT",
            current_price=0.0725,
            wall_price=0.0715,
            wall_value_usd=1500.0,
            buy_walls_count=3,
            has_dominant_wall=True,
            bid_to_ask_ratio=1.5
        )

        report = self.engine.evaluate("VELVET/USDT", self.df_valid, ob_wall, self.mock_pivot_above)
        self.assertIn(report.status, [ConfluenceStatus.APPROVED])
        self.assertGreaterEqual(report.active_engines_count, 2)
        self.assertGreaterEqual(report.confidence_score, 85.0)

    def test_bearish_pivot_strictly_rejected(self):
        """Hard Gate: Price below pivot must be REJECTED immediately."""
        ob_wall = OrderBookWallResult(
            symbol="VELVET/USDT",
            current_price=0.070,
            wall_price=0.069,
            wall_value_usd=5000.0,
            buy_walls_count=5,
            has_dominant_wall=True,
            bid_to_ask_ratio=2.0
        )
        report = self.engine.evaluate("VELVET/USDT", self.df_valid, ob_wall, self.mock_pivot_bearish)
        self.assertEqual(report.status, ConfluenceStatus.REJECTED)
        self.assertEqual(report.active_engines_count, 0)


if __name__ == "__main__":
    unittest.main()