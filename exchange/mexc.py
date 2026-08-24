"""
Phase 6 — MEXC public REST market-data client.

No API key is required for the public endpoints used here.
The client is intentionally small and strategy-agnostic.

Endpoint paths can be overridden by configuration because exchange APIs can
change. The adapter normalizes the response into the project's Candle model.
"""

from __future__ import annotations
import json
import time
import urllib.request
import urllib.error
import urllib.parse
from typing import List
from data.models import Candle
from data.validation import normalize_candles, DataQualityError
from data.closed_candle import closed_only
from data.cache import TTLCache


class ExchangeError(RuntimeError):
    pass


class RateLimitError(ExchangeError):
    pass


class MEXCPublicClient:
    BASE_URL="https://api.mexc.com"

    INTERVALS={
        "1m":"1m","5m":"5m","15m":"15m","30m":"30m",
        "1h":"1H","4h":"4H","1d":"1D","1w":"1W",
    }

    def __init__(self, base_url=None, timeout=10, cache_ttl=5, user_agent="ProCryptoBot/6.0"):
        self.base_url=(base_url or self.BASE_URL).rstrip("/")
        self.timeout=timeout
        self.cache=TTLCache(cache_ttl)
        self.user_agent=user_agent

    def _get_json(self,path,params):
        query="&".join(
            f"{k}={urllib.parse.quote(str(v),safe='')}"
            for k,v in params.items() if v is not None
        )
        url=f"{self.base_url}{path}?{query}"
        req=urllib.request.Request(
            url,
            headers={"User-Agent":self.user_agent,"Accept":"application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req,timeout=self.timeout) as resp:
                status=resp.status
                body=resp.read()
        except urllib.error.HTTPError as e:
            if e.code in (418,429):
                raise RateLimitError(f"MEXC rate limited: HTTP {e.code}") from e
            raise ExchangeError(f"MEXC HTTP {e.code}") from e
        except (urllib.error.URLError,TimeoutError) as e:
            raise ExchangeError(f"MEXC network error: {e}") from e

        if status != 200:
            raise ExchangeError(f"MEXC unexpected HTTP status {status}")
        try:
            return json.loads(body.decode("utf-8"))
        except Exception as e:
            raise ExchangeError("MEXC returned invalid JSON") from e

    def klines(self,symbol,timeframe,limit=500,now_ms=None,closed=True) -> List[Candle]:
        if timeframe not in self.INTERVALS:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        limit=max(1,min(int(limit),1000))
        key=("klines",symbol,timeframe,limit,closed)
        cached=self.cache.get(key)
        if cached is not None:
            return cached

        import urllib.parse
        raw=self._get_json(
            "/api/v3/klines",
            {"symbol":symbol.upper(),"interval":self.INTERVALS[timeframe],"limit":limit},
        )
        rows=normalize_candles(raw)
        if closed:
            rows=closed_only(rows,timeframe,now_ms)
        self.cache.set(key,rows)
        return rows

    # Compatibility methods for the Phase 4 market manager.
    def get_klines(self, symbol, timeframe, limit=500, **kwargs):
        return self.klines(symbol, timeframe, limit=limit, **kwargs)

    def ticker_24h(self, symbol):
        data = self._get_json("/api/v3/ticker/24hr", {"symbol": symbol.upper()})
        return data

    def get_ticker_24h(self, symbol, use_cache=True):
        return self.ticker_24h(symbol)

    def get_spread(self, symbol):
        book = self._get_json("/api/v3/depth", {"symbol": symbol.upper(), "limit": 5})
        bid = float(book["bids"][0][0])
        ask = float(book["asks"][0][0])
        return (ask - bid) / bid * 100 if bid else None

    def symbols(self):
        data = self._get_json("/api/v3/exchangeInfo", {})
        return [
            s["symbol"] for s in data.get("symbols", [])
            if s.get("status") == "1" and s.get("quoteAsset") == "USDT"
        ]

    def get_all_symbols(self):
        return self.symbols()
