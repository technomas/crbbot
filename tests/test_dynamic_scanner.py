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
        # Below-standard liquidity can be admitted only when the fast scan
        # sees a strong leading setup. Leveraged, non-USDT, and stable-base
        # pairs remain excluded.
        self.assertEqual(
            {x.symbol for x in result},
            {"AAAUSDT", "DDDUSDT"},
        )
        self.assertEqual(
            next(x for x in result if x.symbol == "DDDUSDT").signal_tier,
            "EARLY_SPECULATIVE",
        )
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

    def test_weak_below_floor_candidate_is_not_admitted(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"WEAKUSDT","quoteVolume":"500000",
            "priceChangePercent":"0",
        }]
        original = c.klines

        def steady_volume(symbol, timeframe, limit=500, closed=True, **kwargs):
            rows = original(symbol, timeframe, limit=limit, closed=closed, **kwargs)
            return [
                C(row.close, row.high, row.low, 1000.0)
                for row in rows
            ]

        c.klines = steady_volume
        result=DynamicMarketScanner(
            c,
            min_quote_volume=1_000_000,
            min_fast_score=0,
        ).discover()
        self.assertEqual(result, [])

    def test_minimum_fast_window_of_24_is_accepted(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"WINDOWUSDT","quoteVolume":"5000000",
            "priceChangePercent":"1",
        }]
        original = c.klines

        def twenty_four_candles(symbol, timeframe, limit=500, closed=True, **kwargs):
            return original(symbol, timeframe, limit=24, closed=closed, **kwargs)

        c.klines = twenty_four_candles
        result=DynamicMarketScanner(
            c,
            fast_candle_limit=24,
            min_fast_score=0,
        ).discover()
        self.assertEqual([x.symbol for x in result], ["WINDOWUSDT"])

    def test_gradual_volume_accumulation_reaches_early_tier(self):
        c=FakeClient()
        c.tickers=[{
            "symbol":"ACCUMUSDT","quoteVolume":"500000",
            "priceChangePercent":"0",
        }]
        original = c.klines

        def gradual_accumulation(symbol, timeframe, limit=500, closed=True, **kwargs):
            rows = original(symbol, timeframe, limit=limit, closed=closed, **kwargs)
            for index, row in enumerate(rows):
                volume = 1600.0 if index >= len(rows) - 5 else 1000.0
                rows[index] = C(row.close, row.high, row.low, volume)
            return rows

        c.klines = gradual_accumulation
        result=DynamicMarketScanner(
            c,
            min_quote_volume=1_000_000,
            min_fast_score=100,
        ).discover()
        self.assertEqual([x.symbol for x in result], ["ACCUMUSDT"])
        self.assertEqual(result[0].signal_tier, "EARLY_SPECULATIVE")
        self.assertGreaterEqual(result[0].volume_trend_ratio, 1.25)

if __name__=="__main__": unittest.main()
