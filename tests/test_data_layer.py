"""
Unit tests for Market Data Layer: Universe Filtering and MEXC Client.
Validates zero lookahead bias, liquidity walls, and volume thresholds.
"""

import unittest
from unittest.mock import MagicMock
import pandas as pd

from src.data.universe import UniverseManager, UniverseFilterConfig
from src.data.mexc_client import MexcSpotClient


class TestDataLayer(unittest.TestCase):
    """Test suite for universe filtering and order book walls."""

    def setUp(self):
        self.config = UniverseFilterConfig(min_24h_volume_usd=250000.0, max_spread_pct=0.60)
        self.manager = UniverseManager(config=self.config)

    def test_volume_threshold_accepts_gems(self):
        """Pairs with $650k volume should be accepted under the customized $250k threshold."""
        ticker = {
            "symbol": "VELVET/USDT",
            "bid": 0.072300,
            "ask": 0.072400,
            "last": 0.072350,
            "quoteVolume": 650000.0  # حجم بين 500k و 850k
        }
        result = self.manager.evaluate_ticker(ticker)
        self.assertTrue(result.is_qualified, f"Failed with reason: {result.disqualification_reason}")
        self.assertEqual(result.symbol, "VELVET/USDT")

    def test_low_volume_rejected(self):
        """Pairs with volume below $250k must be disqualified."""
        ticker = {
            "symbol": "DEADCOIN/USDT",
            "bid": 0.0100,
            "ask": 0.0101,
            "last": 0.0100,
            "quoteVolume": 80000.0  # أقل من 250k
        }
        result = self.manager.evaluate_ticker(ticker)
        self.assertFalse(result.is_qualified)
        self.assertIn("below $250,000", result.disqualification_reason)

    def test_blacklist_stablecoins_and_leveraged(self):
        """Stablecoins and leveraged ETFs must be excluded immediately."""
        usdc_ticker = {
            "symbol": "USDC/USDT",
            "bid": 1.000,
            "ask": 1.001,
            "last": 1.000,
            "quoteVolume": 5000000.0
        }
        self.assertFalse(self.manager.evaluate_ticker(usdc_ticker).is_qualified)

        etf_ticker = {
            "symbol": "BTC3L/USDT",
            "bid": 2.50,
            "ask": 2.51,
            "last": 2.50,
            "quoteVolume": 1000000.0
        }
        self.assertFalse(self.manager.evaluate_ticker(etf_ticker).is_qualified)

    def test_spread_protection(self):
        """Pairs with spread > 0.60% must be disqualified."""
        high_spread_ticker = {
            "symbol": "WIDE/USDT",
            "bid": 1.000,
            "ask": 1.015,  # سبريد 1.5%
            "last": 1.005,
            "quoteVolume": 500000.0
        }
        result = self.manager.evaluate_ticker(high_spread_ticker)
        self.assertFalse(result.is_qualified)
        self.assertIn("Spread", result.disqualification_reason)

    def test_zero_lookahead_drops_forming_candle(self):
        """fetch_closed_ohlcv must strictly drop the active forming candle."""
        client = MexcSpotClient()
        mock_exchange = MagicMock()
        
        # محاكاة 5 شموع قادمة من المنصة
        mock_candles = [
            [1000, 1.0, 1.1, 0.9, 1.05, 100],
            [2000, 1.05, 1.2, 1.0, 1.15, 120],
            [3000, 1.15, 1.25, 1.1, 1.20, 110],
            [4000, 1.20, 1.30, 1.18, 1.25, 130],
            [5000, 1.25, 1.35, 1.22, 1.28, 50],   # الشمعة المفتوحة الأخيرة
        ]
        mock_exchange.fetch_ohlcv.return_value = mock_candles
        client.exchange = mock_exchange

        df = client.fetch_closed_ohlcv("VELVET/USDT", timeframe="15m", limit=4)
        
        # يجب أن يعيد فقط 4 شموع مغلقة، ويحذف الشمعة الخامسة المفتوحة
        self.assertEqual(len(df), 4)
        self.assertEqual(df.iloc[-1]["timestamp"], 4000)

    def test_order_book_wall_detection(self):
        """Order book parser should identify significant buy walls within 2.5%."""
        client = MexcSpotClient()
        mock_exchange = MagicMock()

        # محاكاة دفتر أوامر يحتوي على جدار شراء ضخم عند 0.071000 (حوالي 1.8% تحت السعر)
        mock_ob = {
            "bids": [
                [0.072300, 100.0],
                [0.072200, 120.0],
                [0.072000, 150.0],
                [0.071000, 3000.0],  # جدار سيولة كبير (3000 وحدة)
            ],
            "asks": [
                [0.072400, 110.0],
                [0.072500, 130.0],
            ]
        }
        mock_exchange.fetch_order_book.return_value = mock_ob
        client.exchange = mock_exchange

        wall_result = client.fetch_order_book_walls("VELVET/USDT", depth=20, wall_mult=3.0)
        
        self.assertTrue(wall_result.has_dominant_wall)
        self.assertEqual(wall_result.wall_price, 0.071000)
        self.assertGreater(wall_result.wall_value_usd, 200.0)


if __name__ == "__main__":
    unittest.main()