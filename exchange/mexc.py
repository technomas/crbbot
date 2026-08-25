
"""
MEXC public REST market-data client.

Public endpoints only; no API key is required.
Includes bounded retries for transient network/rate-limit/server failures.
"""

from __future__ import annotations
import json
import time
import urllib.request
import urllib.error
import urllib.parse
from typing import List

from data.models import Candle
from data.validation import normalize_candles
from data.closed_candle import closed_only
from data.cache import TTLCache


class ExchangeError(RuntimeError):
    pass


class RateLimitError(ExchangeError):
    pass


class MEXCPublicClient:
    BASE_URL = "https://api.mexc.com"

    INTERVALS = {
        "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
        "1h": "60m", "4h": "4h", "1d": "1d", "1w": "1W",
    }

    def __init__(
        self,
        base_url=None,
        timeout=10,
        cache_ttl=5,
        user_agent="ProCryptoBot/9.0",
        attempts=3,
        base_delay=0.5,
        max_delay=4.0,
        sleeper=time.sleep,
    ):
        self.base_url = (base_url or self.BASE_URL).rstrip("/")
        self.timeout = timeout
        self.cache = TTLCache(cache_ttl)
        self.user_agent = user_agent
        self.attempts = max(1, int(attempts))
        self.base_delay = float(base_delay)
        self.max_delay = float(max_delay)
        self.sleep = sleeper

    def _get_json_once(self, path, params):
        query = "&".join(
            f"{k}={urllib.parse.quote(str(v), safe='')}"
            for k, v in params.items() if v is not None
        )
        url = f"{self.base_url}{path}?{query}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
            },
            method="GET",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status = resp.status
                body = resp.read()
        except urllib.error.HTTPError as exc:
            try:
                error_body = exc.read().decode("utf-8", errors="replace")[:1000]
            except Exception:
                error_body = ""
            detail = f"; body={error_body}" if error_body else ""
            if exc.code in (418, 429):
                raise RateLimitError(f"MEXC rate limited: HTTP {exc.code}{detail}") from exc
            if exc.code >= 500:
                raise ExchangeError(f"MEXC server error: HTTP {exc.code}{detail}") from exc
            raise ExchangeError(f"MEXC HTTP {exc.code}{detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ExchangeError(f"MEXC network error: {exc}") from exc

        if status != 200:
            raise ExchangeError(f"MEXC unexpected HTTP status {status}")

        try:
            data = json.loads(body.decode("utf-8"))
        except Exception as exc:
            raise ExchangeError("MEXC returned invalid JSON") from exc

        if isinstance(data, dict) and ("code" in data or "errorCode" in data):
            code = data.get("code", data.get("errorCode"))
            message = data.get("msg", data.get("message", "MEXC API error"))
            raise ExchangeError(f"MEXC API error code={code}: {message}")

        return data

    def _get_json(self, path, params):
        last = None
        for attempt in range(self.attempts):
            try:
                return self._get_json_once(path, params)
            except (RateLimitError, ExchangeError) as exc:
                last = exc
                if attempt >= self.attempts - 1:
                    raise
                delay = min(self.max_delay, self.base_delay * (2 ** attempt))
                self.sleep(delay)
        raise last

    def ticker_24h_all(self):
        """Return all public 24h spot tickers in one API request."""
        key = ("ticker24h_all",)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        data = self._get_json("/api/v3/ticker/24hr", {})
        if not isinstance(data, list):
            raise ExchangeError("MEXC all-ticker response is not a list")
        self.cache.set(key, data)
        return data

    def ticker_24h(self, symbol):
        key = ("ticker24h", symbol.upper())
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        data = self._get_json("/api/v3/ticker/24hr", {"symbol": symbol.upper()})
        if not isinstance(data, dict):
            raise ExchangeError("MEXC ticker response is not an object")
        self.cache.set(key, data)
        return data

    def spread_percent(self, symbol):
        ticker = self.ticker_24h(symbol)
        try:
            bid = float(ticker.get("bidPrice"))
            ask = float(ticker.get("askPrice"))
            mid = (bid + ask) / 2.0
            if bid <= 0 or ask <= 0 or mid <= 0:
                return None
            return (ask - bid) / mid * 100.0
        except (TypeError, ValueError):
            return None

    def klines(self, symbol, timeframe, limit=500, now_ms=None, closed=True):
        if timeframe not in self.INTERVALS:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        limit = max(1, min(int(limit), 1000))
        key = ("klines", symbol.upper(), timeframe, limit, closed)
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        raw = self._get_json(
            "/api/v3/klines",
            {
                "symbol": symbol.upper(),
                "interval": self.INTERVALS[timeframe],
                "limit": limit,
            },
        )
        rows = normalize_candles(raw)
        if closed:
            rows = closed_only(rows, timeframe, now_ms)
        self.cache.set(key, rows)
        return rows
