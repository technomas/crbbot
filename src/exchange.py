"""Read-only MEXC Spot REST client. No API keys or order endpoints are used."""
from __future__ import annotations

import time
from typing import Any, Dict, List

import pandas as pd
import requests

BASE_URL = "https://api.mexc.com"
TIMEFRAME_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
                "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
# MEXC Spot REST names its 60-minute interval "60m" (not "1h").
MEXC_INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
                 "1h": "60m", "4h": "4h", "1d": "1d"}


class ExchangeClient:
    """Public MEXC Spot API wrapper with bounded retries and explicit timeouts."""
    def __init__(self, settings: Dict[str, Any]):
        self.settings = settings
        cfg = settings.get("exchange", {})
        self.timeout = max(2, float(cfg.get("request_timeout_ms", 10000)) / 1000)
        self.max_retries = max(0, int(cfg.get("max_retries", 2)))
        self.backoff = max(0.1, float(cfg.get("retry_backoff_seconds", 0.5)))
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "MEXC-Spot-Setup-Scanner/1.0"})

    def _get(self, path: str, params: dict | None = None) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(BASE_URL + path, params=params, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
                if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0"):
                    raise RuntimeError(f"MEXC API returned code {payload.get('code')}")
                return payload
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff * (2 ** attempt))
        detail = f" ({type(last_error).__name__}: {last_error})" if last_error else ""
        raise RuntimeError(f"MEXC public request failed: {path}{detail}") from last_error

    def fetch_tickers(self) -> Dict[str, Any]:
        """Return normalized USDT spot ticker records compatible with universe.py."""
        rows = self._get("/api/v3/ticker/24hr")
        if not isinstance(rows, list):
            raise RuntimeError("Unexpected MEXC ticker response (expected a list)")
        out: Dict[str, Any] = {}
        quote_asset = str(self.settings.get("universe", {}).get("quote_asset", "USDT")).upper()
        for row in rows:
            raw_symbol = str(row.get("symbol", "")).upper()
            if not raw_symbol.endswith(quote_asset) or len(raw_symbol) <= len(quote_asset):
                continue
            symbol = raw_symbol[:-len(quote_asset)] + f"/{quote_asset}"
            try:
                out[symbol] = {
                    **row, "symbol": symbol, "active": True,
                    "last": float(row.get("lastPrice", 0) or 0),
                    "bid": float(row.get("bidPrice", 0) or 0),
                    "ask": float(row.get("askPrice", 0) or 0),
                    "quoteVolume": float(row.get("quoteVolume", 0) or 0),
                    # MEXC's REST priceChangePercent is a ratio (e.g. 0.004 = 0.4%).
                    "priceChangePercent": float(row.get("priceChangePercent", 0) or 0) * 100.0,
                }
            except (TypeError, ValueError):
                continue
        return out

    def fetch_closed_ohlcv(self, symbol: str, timeframe: str, limit: int) -> pd.DataFrame:
        """Fetch candles and exclude any candle whose close time is not in the past."""
        if timeframe not in TIMEFRAME_MS:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        raw_symbol = symbol.replace("/", "").upper()
        rows = self._get("/api/v3/klines", {"symbol": raw_symbol, "interval": MEXC_INTERVAL[timeframe], "limit": min(1000, int(limit) + 2)})
        if not isinstance(rows, list) or not rows:
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
        now_ms = int(time.time() * 1000)
        parsed = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            try:
                open_ms = int(row[0])
                close_ms = int(row[6]) if len(row) > 6 and row[6] is not None else open_ms + TIMEFRAME_MS[timeframe] - 1
                if close_ms >= now_ms:
                    continue
                vals = [float(row[i]) for i in range(1, 6)]
                o, h, low, close, volume = vals
                if min(o, h, low, close) <= 0 or volume < 0 or h < max(o, close, low) or low > min(o, close, h):
                    continue
                parsed.append([open_ms, o, h, low, close, volume])
            except (TypeError, ValueError, OverflowError):
                continue
        df = pd.DataFrame(parsed, columns=["timestamp", "open", "high", "low", "close", "volume"])
        if df.empty:
            return df
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df = df.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
        return df.tail(int(limit)).reset_index(drop=True)

    def fetch_order_book_metrics(self, symbol: str, limit: int | None = None, notional_usd: float | None = None) -> Dict[str, float]:
        cfg = self.settings.get("exchange", {})
        limit = max(5, min(100, int(limit or cfg.get("orderbook_depth_limit", 50))))
        notional = max(1.0, float(notional_usd or cfg.get("orderbook_notional_usd", 1000.0)))
        ob = self._get("/api/v3/depth", {"symbol": symbol.replace("/", "").upper(), "limit": limit})
        bids = ob.get("bids", []) if isinstance(ob, dict) else []
        asks = ob.get("asks", []) if isinstance(ob, dict) else []
        if not bids or not asks:
            raise RuntimeError("Order book is empty")
        bids = sorted([[float(p), float(q)] for p, q, *_ in bids if float(p) > 0 and float(q) > 0], reverse=True)
        asks = sorted([[float(p), float(q)] for p, q, *_ in asks if float(p) > 0 and float(q) > 0])
        if not bids or not asks:
            raise RuntimeError("Order book has no valid levels")
        bid, ask = bids[0][0], asks[0][0]
        if ask < bid:
            raise RuntimeError("Order book is crossed")
        mid = (bid + ask) / 2
        bid_depth = sum(p*q for p, q in bids if p >= mid * 0.99)
        ask_depth = sum(p*q for p, q in asks if p <= mid * 1.01)
        remaining, base_filled, quote_cost = notional, 0.0, 0.0
        for price, qty in asks:
            take = min(remaining, price * qty)
            quote_cost += take
            base_filled += take / price
            remaining -= take
            if remaining <= 1e-9:
                break
        if remaining > 1e-6 or base_filled <= 0:
            slippage = 999.0
        else:
            slippage = max(0.0, ((quote_cost / base_filled / mid) - 1) * 100)
        total = bid_depth + ask_depth
        return {
            "spread_pct": round((ask - bid) / mid * 100, 5),
            "bid_depth_1pct_usd": round(bid_depth, 2),
            "ask_depth_1pct_usd": round(ask_depth, 2),
            "est_slippage_pct": round(slippage, 5),
            "slippage_notional_usd": round(notional, 2),
            "bid_ask_imbalance": round((bid_depth - ask_depth) / total, 4) if total else 0.0,
        }
