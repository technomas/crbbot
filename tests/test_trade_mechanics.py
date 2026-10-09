"""
Unit tests for Trade Mechanics, Target Multipliers, and Risk Sizing.
"""

import unittest
from src.strategy.trade_mechanics import TradeMechanicsEngine


class TestTradeMechanics(unittest.TestCase):
    """Test suite for R:R multipliers and trailing stop precision."""

    def setUp(self):
        self.engine = TradeMechanicsEngine(
            default_account_capital=1000.0,
            risk_per_trade_usd=20.0
        )

    def test_multi_tier_rr_targets_exactness(self):
        """Validates that TP1, TP2, TP3 strictly match 1:2.0, 1:3.5, and 1:5.5 R:R."""
        entry = 0.072350
        base_low = 0.061000
        atr = 0.000524  # Buffer = 0.000262 -> SL = 0.060738

        plan = self.engine.build_trade_plan(
            symbol="VELVET/USDT",
            entry_price=entry,
            base_low_price=base_low,
            current_atr=atr,
            dollar_risk=20.0
        )

        risk_distance = entry - plan.stop_loss_price

        # تحقق من دقة الأهداف الثلاثة
        expected_tp1 = entry + (risk_distance * 2.0)
        expected_tp2 = entry + (risk_distance * 3.5)
        expected_tp3 = entry + (risk_distance * 5.5)

        self.assertAlmostEqual(plan.tp1_price, expected_tp1, places=5)
        self.assertAlmostEqual(plan.tp2_price, expected_tp2, places=5)
        self.assertAlmostEqual(plan.tp3_price, expected_tp3, places=5)

    def test_position_sizing_formula(self):
        """Verifies Position Size = Dollar Risk / (SL% / 100)."""
        entry = 1.00
        base_low = 0.85
        atr = 0.00  # SL = 0.85 -> SL% = 15%

        plan = self.engine.build_trade_plan(
            symbol="TEST/USDT",
            entry_price=entry,
            base_low_price=base_low,
            current_atr=atr,
            dollar_risk=15.0  # $15 مخاطرة
        )

        # 15$ مخاطرة مع 15% وقف = يجب أن يكون حجم الدخول 100$ بالضبط
        self.assertAlmostEqual(plan.position_size_usd, 100.0, places=1)

    def test_trailing_stop_stepping_levels(self):
        """Verifies stepped trail levels are above entry price."""
        entry = 0.072350
        plan = self.engine.build_trade_plan(
            symbol="VELVET/USDT",
            entry_price=entry,
            base_low_price=0.060,
            current_atr=0.001
        )

        self.assertGreater(plan.trailing.step_1_price, entry)
        self.assertGreater(plan.trailing.step_2_price, plan.trailing.step_1_price)
        self.assertGreater(plan.trailing.step_3_price, plan.trailing.step_2_price)


if __name__ == "__main__":
    unittest.main()