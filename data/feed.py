"""
Unified market-data feed.

Fetches each timeframe independently and guarantees that downstream callers
receive only normalized closed candles.
"""

from __future__ import annotations
from typing import Dict
from data.models import MarketSnapshot
from data.validation import DataQualityError


class MarketDataFeed:
    def __init__(self, client):
        self.client=client

    def fetch(self,symbol,timeframes=("15m","1h","4h","1d","1w"),limit=300,now_ms=None):
        result={}
        for tf in timeframes:
            candles=self.client.klines(symbol,tf,limit=limit,now_ms=now_ms,closed=True)
            if len(candles)<50:
                raise DataQualityError(
                    f"{symbol} {tf}: insufficient closed candles ({len(candles)})"
                )
            result[tf]=MarketSnapshot(symbol,tf,candles,int(now_ms or 0))
        return result
