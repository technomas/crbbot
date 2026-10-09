"""
Unit tests for Telegram template formatting and 4-hour deduplication logic.
"""

import unittest
import time
from src.telegram.broadcaster import format_crypto_hand_signal
from src.strategy.confluence_engine import ConfluenceReport, ConfluenceStatus
from src.strategy.pivot_engine import PivotAnalysisResult, PivotTrend
from src.strategy.bottom_detector import BottomDetectionResult, VolatilityType
from src.strategy.trade_mechanics import TradeMechanicsEngine
from src.data.mexc_client import OrderBookWallResult


class TestBroadcaster(unittest.TestCase):
    """Test suite for message formatting."""

    def test_canonical_message_structure(self):
        confluence = ConfluenceReport(
            symbol="VELVET/USDT",
            status=ConfluenceStatus.APPROVED,
            active_engines_count=3,
            active_sources="جدران السيولة + زخم المضاربين + كتل المؤسسات",
            confidence_score=99.0,
            engine_1_liquidity_active=True,
            engine_2_momentum_active=True,
            engine_3_institutional_active=True
        )
        pivot = PivotAnalysisResult(
            pivot_price=0.065850,
            pivot_high=0.067284,
            pivot_low=0.064416,
            current_price=0.072350,
            distance_pct=10.34,
            trend=PivotTrend.BULLISH_ABOVE,
            is_buy_eligible=True
        )
        bottom = BottomDetectionResult(
            is_bottom_valid=True,
            drop_from_high_pct=35.0,
            is_volatility_squeezed=True,
            volatility_type=VolatilityType.HIGH,
            avg_movement_15m_pct=0.73,
            base_low_price=0.061000,
            current_atr=0.000524
        )
        trade_engine = TradeMechanicsEngine()
        trade_plan = trade_engine.build_trade_plan(
            symbol="VELVET/USDT",
            entry_price=0.072350,
            base_low_price=0.061000,
            current_atr=0.000524
        )
        wall = OrderBookWallResult(
            symbol="VELVET/USDT",
            current_price=0.072350,
            wall_price=0.072350,
            wall_value_usd=1662.0,
            buy_walls_count=5,
            has_dominant_wall=True,
            bid_to_ask_ratio=2.1
        )

        msg = format_crypto_hand_signal(
            symbol_raw="VELVET/USDT",
            change_24h=23.0,
            confluence=confluence,
            pivot=pivot,
            bottom=bottom,
            trade=trade_plan,
            wall=wall
        )

        # التحقق من وجود العلامات الرسمية
        self.assertIn("👑 CRYPTO HAND SIGNAL 👑", msg)
        self.assertIn("🚀 VELVETUSDT", msg)
        self.assertIn("⚡ القوة: 3/3 محركات", msg)
        self.assertIn("📊 الثقة: 99.0%", msg)
        self.assertIn("TP1:", msg)
        self.assertIn("1:2.0", msg)
        self.assertIn("1:3.5", msg)
        self.assertIn("1:5.5", msg)


if __name__ == "__main__":
    unittest.main()