"""
Phase 6 — canonical market-data contracts.
All downstream strategy components consume these normalized objects.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, List


@dataclass(frozen=True)
class Candle:
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def is_valid(self):
        return (
            self.timestamp > 0
            and self.open > 0 and self.high > 0
            and self.low > 0 and self.close > 0
            and self.high >= max(self.open, self.close, self.low)
            and self.low <= min(self.open, self.close, self.high)
            and self.volume >= 0
        )


@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    timeframe: str
    candles: List[Candle]
    fetched_at_ms: int

    @property
    def closed_candles(self):
        return self.candles
