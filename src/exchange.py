"""
MEXC exchange client.

Responsibilities:
- Fetch closed candles only.
- Retry transient failures.
- Fetch ticker list.
- Fetch order book liquidity metrics.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List

import ccxt
import pandas as pd


class ExchangeClient:
    """MEXC Spot market data client using ccxt."""

    def __init__(self, settings: Dict[str, Any]):
        self.settings = settings
        exchange_cfg = settings["exchange"]

        self.exchange = ccxt.mexc(
            {
                "enableRateLimit": True,
                "timeout": exchange_cfg.get("request_timeout_ms", 10000),
                "options": {
                    "defaultType": "spot",
                },
            }
        )

    def _retry(self, fn, *args, **kwargs):
        """Retry exchange calls with exponential backoff."""
        max_retries = int(self.settings["exchange"].get("max_retries", 3))
        backoff = float(self.settings["exchange"].get("retry_backoff_seconds", 1.0))

        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                last_error = exc
                if attempt >= max_retries:
                    break
                time.sleep(backoff * (2 ** attempt))

        raise RuntimeError("Exchange request failed after retries") from last_error

    def fetch_tickers(self) -> Dict[str, Any]:
        """Fetch all tickers."""
        return self._retry(self.exchange.fetch_tickers)

    def fetch_closed_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
    ) -> pd.DataFrame:
        """
        Fetch OHLCV candles and drop the currently forming candle.

        This prevents lookahead bias and avoids confirming signals from
        an unclosed candle.
        """
        raw = self._retry(
            self.exchange.fetch_ohlcv,
            symbol,
            timeframe=timeframe,
            limit=limit + 1,
        )

        if not raw:
            return pd.DataFrame()

        df = pd.DataFrame(
            raw,
            columns=["timestamp", "open", "high", "low", "close", "volume"],
        )

        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)

        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df = (
            df.drop_duplicates(subset=["timestamp"])
            .sort_values("timestamp")
            .reset_index(drop=True)
        )

        if len(df) <= 1:
            return pd.DataFrame()

        # Strict rule: drop the last forming candle.
        return df.iloc[:-1].copy().reset_index(drop=True)

    def fetch_order_book_metrics(
        self,
        symbol: str,
        limit: int | None = None,
        notional_usd: float | None = None,
    ) -> Dict[str, float]:
        """
        Fetch practical liquidity metrics from the order book.

        Returns:
        - spread_pct
        - bid_depth_1pct_usd
        - ask_depth_1pct_usd
        - est_slippage_pct
        - bid_ask_imbalance
        """
        limit = limit or int(self.settings["exchange"].get("orderbook_depth_limit", 50))
        notional_usd = notional_usd or float(
            self.settings["exchange"].get("orderbook_notional_usd", 1000.0)
        )

        ob = self._retry(self.exchange.fetch_order_book, symbol, limit)

        bids: List[List[float]] = ob.get("bids", [])
        asks: List[List[float]] = ob.get("asks", [])

        if not bids or not asks:
            return {
                "spread_pct": 999.0,
                "bid_depth_1pct_usd": 0.0,
                "ask_depth_1pct_usd": 0.0,
                "est_slippage_pct": 999.0,
                "bid_ask_imbalance": 0.0,
            }

        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])

        if best_bid <= 0 or best_ask <= 0:
            return {
                "spread_pct": 999.0,
                "bid_depth_1pct_usd": 0.0,
                "ask_depth_1pct_usd": 0.0,
                "est_slippage_pct": 999.0,
                "bid_ask_imbalance": 0.0,
            }

        mid = (best_bid + best_ask) / 2.0
        spread_pct = ((best_ask - best_bid) / mid) * 100.0 if mid > 0 else 999.0

        bid_cutoff = best_bid * 0.99
        ask_cutoff = best_ask * 1.01

        bid_depth_1pct_usd = 0.0
        ask_depth_1pct_usd = 0.0

        for price, amount in bids:
            price = float(price)
            amount = float(amount)
            if price >= bid_cutoff:
                bid_depth_1pct_usd += price * amount

        for price, amount in asks:
            price = float(price)
            amount = float(amount)
            if price <= ask_cutoff:
                ask_depth_1pct_usd += price * amount

        # Estimate slippage for a market buy of notional_usd.
        remaining = float(notional_usd)
        filled_base = 0.0
        total_cost = 0.0

        for price, amount in asks:
            if remaining <= 0:
                break

            price = float(price)
            amount = float(amount)
            level_value = price * amount
            take_value = min(remaining, level_value)

            total_cost += take_value
            filled_base += take_value / price
            remaining -= take_value

        avg_fill_price = total_cost / filled_base if filled_base > 0 else best_ask
        est_slippage_pct = ((avg_fill_price - mid) / mid) * 100.0 if mid > 0 else 999.0

        total_depth = bid_depth_1pct_usd + ask_depth_1pct_usd
        bid_ask_imbalance = (
            (bid_depth_1pct_usd - ask_depth_1pct_usd) / total_depth
            if total_depth > 0
            else 0.0
        )

        return {
            "spread_pct": round(spread_pct, 4),
            "bid_depth_1pct_usd": round(bid_depth_1pct_usd, 2),
            "ask_depth_1pct_usd": round(ask_depth_1pct_usd, 2),
            "est_slippage_pct": round(est_slippage_pct, 4),
            "bid_ask_imbalance": round(bid_ask_imbalance, 4),
        }