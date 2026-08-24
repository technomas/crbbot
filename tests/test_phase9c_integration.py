import os, tempfile, unittest
from types import SimpleNamespace

from data.models import Candle
from production.engine import ProductionAnalyzer
from runtime.signals import PersistentSignalRegistry, SignalIdentity


def candles(n=220, base=100.0):
    rows=[]
    for i in range(n):
        # Controlled oscillation plus upward drift gives confirmed pivots while
        # retaining a generally bullish series.
        close=base + i*0.25 + (2.0 if i % 12 in (8,9,10) else 0.0)
        open_=close-0.15
        high=close+1.0
        low=close-1.0
        rows.append(Candle(1_700_000_000_000+i*60_000,open_,high,low,close,1000+i))
    return rows

class FakeClient:
    def __init__(self): self.rows=candles()
    def klines(self,symbol,timeframe,limit=300,now_ms=None,closed=True):
        return self.rows[-limit:]
    def ticker_24h(self,symbol):
        return {"quoteVolume":"25000000","lastPrice":str(self.rows[-1].close),
                "bidPrice":str(self.rows[-1].close-0.01),"askPrice":str(self.rows[-1].close+0.01)}
    def spread_percent(self,symbol): return 0.02

class FakeContext:
    def fear_greed(self): return 55
    def btc_dominance(self): return 52.0

class TestPhase9C(unittest.TestCase):
    def test_production_analyzer_is_wired_to_real_interfaces(self):
        a=ProductionAnalyzer(client=FakeClient(),context=FakeContext())
        result=a.analyze("BTCUSDT",now_ms=2_000_000_000_000)
        self.assertEqual(result.symbol,"BTCUSDT")
        self.assertGreaterEqual(result.score,0)
        self.assertLessEqual(result.score,100)
        self.assertIn(result.decision,{"APPROVED","REJECTED"})
        self.assertIn("entry",result.trade_plan)
        self.assertGreater(result.source_candle,0)

    def test_persistent_registry_survives_process_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"state.json")
            identity=SignalIdentity("BTCUSDT","LONG",100,95,110,123)
            r1=PersistentSignalRegistry(path,1000,100)
            self.assertTrue(r1.accept(identity))
            r2=PersistentSignalRegistry(path,1000,100)
            self.assertTrue(r2.is_duplicate(identity))
            self.assertTrue(r2.accept(identity))

if __name__=="__main__": unittest.main()
