import unittest
from dataclasses import dataclass
from production.dynamic_scanner import DynamicMarketScanner

@dataclass
class C:
    close: float
    high: float
    low: float
    volume: float

class FakeClient:
    def __init__(self):
        self.calls=[]
        self.tickers=[
            {"symbol":"AAAUSDT","quoteVolume":"5000000","priceChangePercent":"5", "bidPrice":"99.99", "askPrice":"100.01"},
            {"symbol":"BBBUSD","quoteVolume":"9000000","priceChangePercent":"10"},
            {"symbol":"USDCUSDT","quoteVolume":"9000000","priceChangePercent":"1"},
            {"symbol":"CCC5LUSDT","quoteVolume":"8000000","priceChangePercent":"20"},
            {"symbol":"DDDUSDT","quoteVolume":"500000","priceChangePercent":"30"},
        ]
    def ticker_24h_all(self):
        return self.tickers
    def spread_percent(self, symbol):
        self.calls.append(("spread",symbol)); return 0.1
    def klines(self, symbol, timeframe, limit=500, closed=True, **kwargs):
        self.calls.append(("klines",symbol,timeframe,limit))
        rows=[]
        price=100.0
        for i in range(limit):
            p=price*(1+i*0.001)
            rows.append(C(p,p*1.01,p*0.99,1000*(1.0 if i<limit-1 else 3.0)))
        return rows

class TestDynamicScanner(unittest.TestCase):
    def test_filters_to_usdt_liquid_non_leveraged(self):
        c=FakeClient()
        s=DynamicMarketScanner(c,min_quote_volume=1_000_000,liquidity_universe=200,fast_candidates=10)
        result=s.discover()
        # The configured $1M liquidity floor is a hard safety gate; leveraged
        # pairs and non-USDT/stable-base pairs remain excluded.
        self.assertEqual([x.symbol for x in result], ["AAAUSDT"])
        self.assertGreater(result[0].fast_score, 0)


    def test_blacklist_excludes_fixed_pairs(self):
        c=FakeClient()
        c.tickers.extend([
            {"symbol":"BTCUSDT","quoteVolume":"50000000","priceChangePercent":"8",
             "bidPrice":"99.99","askPrice":"100.01"},
            {"symbol":"ETHUSDT","quoteVolume":"40000000","priceChangePercent":"7",
             "bidPrice":"99.99","askPrice":"100.01"},
        ])
        scanner=DynamicMarketScanner(
            c,
            min_quote_volume=1_000_000,
            liquidity_universe=200,
            fast_candidates=10,
            blacklist={"BTCUSDT","ETHUSDT"},
        )
        result=scanner.discover()
        symbols=[x.symbol for x in result]
        self.assertNotIn("BTCUSDT", symbols)
        self.assertNotIn("ETHUSDT", symbols)

    def test_fast_screen_does_not_make_per_symbol_ticker_calls(self):
        c=FakeClient()
        s=DynamicMarketScanner(c,min_quote_volume=1_000_000,fast_candidates=10)
        s.discover()
        self.assertEqual(sum(1 for x in c.calls if x[0]=="spread"),0)

    def test_wide_spread_is_penalized_not_rejected(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"WIDEUSDT","quoteVolume":"5000000",
            "priceChangePercent":"2","bidPrice":"99","askPrice":"101",
        }]
        scanner=DynamicMarketScanner(c,min_quote_volume=1_000_000,fast_candidates=10)
        result=scanner.discover()
        self.assertEqual([x.symbol for x in result], ["WIDEUSDT"])

    def test_early_accumulation_gets_speculative_tier(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"EARLYUSDT","quoteVolume":"5000000",
            "priceChangePercent":"1","bidPrice":"99.99","askPrice":"100.01",
        }]
        # Flat closes keep the market near its local high and the last candle
        # supplies the volume impulse.
        result=DynamicMarketScanner(
            c, min_quote_volume=1_000_000, min_fast_score=100
        ).discover()
        candidate=result[0]
        self.assertEqual(candidate.signal_tier, "EARLY_SPECULATIVE")
        self.assertEqual(candidate.position_size_multiplier, 0.5)

    def test_early_tier_is_based_on_setup_not_low_fast_score(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"EARLY2USDT","quoteVolume":"5000000",
            "priceChangePercent":"2","bidPrice":"99.99","askPrice":"100.01",
        }]
        result=DynamicMarketScanner(c,min_quote_volume=1_000_000,min_fast_score=5).discover()
        candidate=result[0]
        self.assertEqual(candidate.signal_tier, "EARLY_SPECULATIVE")
        self.assertGreater(candidate.accumulation_score, 0)
        self.assertGreaterEqual(candidate.volume_trend_ratio, 1.0)
        self.assertEqual(candidate.position_size_multiplier, 0.5)

if __name__=="__main__": unittest.main()
