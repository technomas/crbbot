import unittest
from strategy.risk_engine import TradePlanEngine, calculate_position_size


class D: pass


def make_data():
    d=D()
    d.symbol="TEST/USDT"
    d.current_price=100.0
    d.atr_4h=2.0
    d.extra={
        "mtf_result":{
            "analyses":{
                "4H":{
                    "last_swing_low":96.0
                }
            }
        }
    }
    d.resistance_levels=[104.0,108.0,112.0,120.0]
    return d


class TestPhase4Risk(unittest.TestCase):
    def test_structural_stop_is_below_swing(self):
        p=TradePlanEngine().build_long_plan(make_data())
        self.assertTrue(p.valid)
        self.assertLess(p.stop_loss,96.0)
        self.assertEqual(p.stop_source,"4H confirmed swing low + ATR buffer")

    def test_tp1_meets_minimum_rr(self):
        p=TradePlanEngine().build_long_plan(make_data())
        self.assertTrue(p.valid)
        self.assertGreaterEqual(p.rr_tp1,1.5)

    def test_targets_are_monotonic(self):
        p=TradePlanEngine().build_long_plan(make_data())
        self.assertTrue(p.tp1 < p.tp2 < p.tp3)

    def test_excessive_stop_is_rejected(self):
        d=make_data()
        d.extra={"mtf_result":{"analyses":{"4H":{"last_swing_low":80.0}}}}
        p=TradePlanEngine().build_long_plan(d)
        self.assertFalse(p.valid)
        self.assertIn("exceeds",p.rejection_reason)

    def test_atr_fallback(self):
        d=make_data()
        d.extra={"mtf_result":{"analyses":{"4H":{"last_swing_low":105.0}}}}
        p=TradePlanEngine().build_long_plan(d)
        self.assertTrue(p.valid)
        self.assertEqual(p.stop_source,"ATR fallback")

    def test_position_size_respects_risk(self):
        s=calculate_position_size(1000,1,100,95)
        self.assertTrue(s.valid)
        self.assertAlmostEqual(s.quantity,2.0,places=6)
        self.assertAlmostEqual(s.notional,200.0,places=6)


if __name__=="__main__":
    unittest.main()
