import unittest
from backtesting.engine import Backtester, Candle
from backtesting.metrics import score_buckets, max_consecutive_losses
from backtesting.walk_forward import walk_forward_splits


class TestPhase5Backtest(unittest.TestCase):
    def test_no_lookahead_signal_callback(self):
        candles=[
            Candle(i,100+i,101+i,99+i,100.5+i) for i in range(10)
        ]
        lengths=[]
        def signal(i, history):
            lengths.append(len(history))
            return None
        r=Backtester().run(candles,signal)
        self.assertEqual(lengths,list(range(1,11)))
        self.assertEqual(r.trades,0)

    def test_sl_and_tp_same_candle_is_conservative(self):
        candles=[
            Candle(0,100,100,100,100),
            Candle(1,100,105,95,100),
        ]
        def signal(i,h):
            if i==0:
                return {"approved":True,"entry":100,"stop_loss":98,
                        "tp1":104,"tp2":106,"tp3":108}
            return None
        r=Backtester(fee_pct_per_side=0,slippage_pct_per_side=0).run(candles,signal)
        self.assertEqual(r.trades,1)
        self.assertEqual(r.trades_data[0]["exit_reason"],"SL_AND_TP_SAME_CANDLE_CONSERVATIVE")
        self.assertLess(r.trades_data[0]["pnl_pct"],0)

    def test_metrics(self):
        rows=[
            {"score":88,"pnl_pct":2,"pnl_amount":20},
            {"score":91,"pnl_pct":-1,"pnl_amount":-10},
            {"score":96,"pnl_pct":3,"pnl_amount":30},
        ]
        b=score_buckets(rows)
        self.assertEqual(b["90-94"]["samples"],1)
        self.assertAlmostEqual(b["90-94"]["win_rate_pct"],0)
        self.assertEqual(max_consecutive_losses(rows),1)

    def test_walk_forward_is_chronological(self):
        items=list(range(20))
        splits=list(walk_forward_splits(items,10,5))
        self.assertEqual(splits[0],(list(range(10)),list(range(10,15))))
        self.assertEqual(splits[1],(list(range(5,15)),list(range(15,20))))

if __name__=="__main__":
    unittest.main()
