import unittest
from strategy.scoring import ScoringEngine, SignalDecision
from strategy.scoring_calibration import bucket_score


class Dummy:
    pass


def base_data():
    d=Dummy()
    d.symbol="TEST/USDT"
    d.current_price=100.0
    d.btc_trend="BULLISH"
    d.btc_dominance_change_24h=-0.2
    d.fear_greed=55
    d.open_interest_change_24h=4
    d.funding_rate=0.01
    d.liquidations_24h=100000
    d.quote_volume_24h=20_000_000
    d.spread=0.05
    d.listing_days=180
    d.relative_volume=1.8
    d.obv_trend="BULLISH"
    d.atr_percent=2.5
    d.risk_reward_tp1=2.5
    d.extra={
        "mtf_result":{
            "aligned_bullish":True,
            "aligned_bearish":False,
            "confidence":0.9,
            "analyses":{
                "1W":{"trend":"BULLISH"},
                "1D":{"trend":"BULLISH"},
                "4H":{"trend":"BULLISH","bos_up":True,"sweep_low":True},
                "1H":{"trend":"BULLISH"},
                "15M":{"trend":"BULLISH"},
            },
        }
    }
    d.ema_fast={"1d":90,"4h":92,"1h":95,"15m":97}
    d.ema_slow={"1d":80,"4h":82,"1h":85,"15m":90}
    d.rsi={"1h":55}
    d.macd_hist={"1h":1.0}
    d.stoch_k={"1h":55}
    d.higher_high=True
    d.higher_low=True
    return d


class TestPhase3Scoring(unittest.TestCase):
    def test_score_is_capped_at_100(self):
        r=ScoringEngine().evaluate_signal(base_data())
        self.assertLessEqual(r.final_score,100)
        self.assertGreaterEqual(r.final_score,0)

    def test_missing_data_never_gets_positive_bonus(self):
        d=base_data()
        d.open_interest_change_24h=None
        d.funding_rate=None
        d.liquidations_24h=None
        r=ScoringEngine().evaluate_signal(d)
        self.assertTrue(any("OI change unavailable" in x for x in r.reasons))
        self.assertTrue(any("Funding unavailable" in x for x in r.reasons))
        self.assertTrue(any("Liquidation cluster unavailable" in x for x in r.reasons))

    def test_mtf_is_consumed_not_recomputed(self):
        d=base_data()
        d.ema_fast={}
        d.ema_slow={}
        r=ScoringEngine().evaluate_signal(d)
        self.assertGreaterEqual(r.category_scores["Trend_MTF"],0)

    def test_low_data_quality_rejects(self):
        d=base_data()
        d.current_price=None
        d.ema_fast={}
        d.ema_slow={}
        d.rsi={}
        d.macd_hist={}
        d.stoch_k={}
        d.relative_volume=None
        d.obv_trend=None
        d.open_interest_change_24h=None
        d.funding_rate=None
        d.liquidations_24h=None
        d.spread=None
        d.quote_volume_24h=None
        d.listing_days=None
        r=ScoringEngine().evaluate_signal(d)
        self.assertEqual(r.decision,SignalDecision.REJECTED.value)

    def test_bucket(self):
        self.assertEqual(bucket_score(92),"90-94")
        self.assertEqual(bucket_score(67),"<70")


if __name__=="__main__":
    unittest.main()
