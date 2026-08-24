import unittest
from runtime.reliability import *
from runtime.signals import *
from runtime.health import HealthState
from runtime.scheduler import IntervalScheduler
from runtime.pipeline import SignalPipeline
class Clock:
    def __init__(self):self.t=0
    def __call__(self):return self.t
    def advance(self,x):self.t+=x
class Feed:
    def fetch(self,*a,**k):return {"4h":"data"}
class TestPhase7(unittest.TestCase):
    def test_breaker(self):
        c=Clock();b=CircuitBreaker(2,10,c)
        for _ in range(2):
            with self.assertRaises(ValueError):b.call(lambda:(_ for _ in ()).throw(ValueError()))
        self.assertEqual(b.state,CircuitState.OPEN)
        with self.assertRaises(CircuitOpenError):b.call(lambda:1)
        c.advance(10);self.assertTrue(b.allow());b.record_success();self.assertEqual(b.state,CircuitState.CLOSED)
    def test_retry(self):
        n=[]
        def f():
            n.append(1)
            if len(n)<3:raise ValueError()
            return 7
        self.assertEqual(retry_call(f,(ValueError,),RetryPolicy(3,0,0,0),lambda _:None),7)
    def test_registry(self):
        c=Clock();r=SignalRegistry(1000,100,c);s=SignalIdentity("BTCUSDT","LONG",100,95,110,123)
        self.assertTrue(r.accept(s));self.assertFalse(r.accept(s));c.advance(100)
        self.assertTrue(r.accept(SignalIdentity("BTCUSDT","LONG",101,96,111,124)))
    def test_health(self):
        h=HealthState();h.scan_started();h.scan_success();h.signal_generated();h.signal_sent();self.assertEqual(h.snapshot()["signals_sent"],1)
    def test_scheduler(self):
        with self.assertRaises(ValueError):IntervalScheduler(0)
    def test_pipeline(self):
        c=Clock();r=SignalRegistry(1000,100,c);h=HealthState()
        def analyzer(s,m):return {"approved":True,"trade_plan":{"direction":"LONG","entry":100,"stop_loss":95,"tp1":110,"tp2":112,"tp3":118},"source_candle":123}
        p=SignalPipeline(Feed(),analyzer,r,h);self.assertEqual(p.scan_symbol("BTCUSDT").status,"APPROVED")
        self.assertEqual(p.scan_symbol("BTCUSDT").status,"DUPLICATE_OR_COOLDOWN")
if __name__=="__main__":unittest.main()
