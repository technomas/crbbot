import unittest
import time
from data.models import Candle
from data.validation import normalize_candles, DataQualityError
from data.closed_candle import closed_only, last_closed
from data.cache import TTLCache
from data.feed import MarketDataFeed


class FakeClient:
    def __init__(self):
        self.calls=0
    def klines(self,symbol,timeframe,limit=300,now_ms=None,closed=True):
        self.calls+=1
        base=(now_ms or 10_000_000)-10*60_000
        # 60 one-minute closed candles, timestamps deliberately unique.
        rows=[]
        for i in range(60):
            ts=base-(59-i)*60_000
            rows.append(Candle(ts,100,101,99,100.5,1000))
        return rows


class TestPhase6Data(unittest.TestCase):
    def test_normalization_sorts_and_deduplicates(self):
        rows=[
            [2000,100,101,99,100.5,10],
            [1000,100,101,99,100.5,10],
            [1000,100,101,99,100.7,11],
        ]
        x=normalize_candles(rows)
        self.assertEqual([c.timestamp for c in x],[1000,2000])
        self.assertEqual(x[0].close,100.7)

    def test_invalid_ohlc_is_rejected(self):
        with self.assertRaises(DataQualityError):
            normalize_candles([[1000,100,90,99,100,10]])

    def test_closed_candle_guard(self):
        now=1_000_000
        tf=60_000
        rows=[
            Candle(now-2*tf,100,101,99,100,1),
            Candle(now-tf,100,101,99,100,1),
            Candle(now,100,101,99,100,1),
        ]
        x=closed_only(rows,"1m",now)
        self.assertEqual(len(x),2)
        self.assertEqual(last_closed(rows,"1m",now).timestamp,now-tf)

    def test_cache(self):
        c=TTLCache(ttl_seconds=60)
        c.set("a",123)
        self.assertEqual(c.get("a"),123)

    def test_feed_returns_all_timeframes(self):
        f=MarketDataFeed(FakeClient())
        x=f.fetch("TEST/USDT",("15m","1h"),limit=60,now_ms=10_000_000)
        self.assertEqual(set(x.keys()),{"15m","1h"})
        self.assertEqual(len(x["15m"].closed_candles),60)


if __name__=="__main__":
    unittest.main()
