"""
Closed-candle guard.

An exchange often returns the currently forming candle as the final row.
The strategy must never consume it.
"""

from __future__ import annotations
import time
from typing import List
from .models import Candle


TIMEFRAME_MS = {
    "1m":60_000, "5m":300_000, "15m":900_000,
    "30m":1_800_000, "1h":3_600_000,
    "4h":14_400_000, "1d":86_400_000,
    "1w":604_800_000,
}


def closed_only(candles: List[Candle], timeframe: str, now_ms: int | None = None) -> List[Candle]:
    tf=TIMEFRAME_MS[timeframe]
    now=int(now_ms if now_ms is not None else time.time()*1000)
    return [c for c in candles if c.timestamp + tf <= now]


def last_closed(candles: List[Candle], timeframe: str, now_ms: int | None = None):
    rows=closed_only(candles,timeframe,now_ms)
    return rows[-1] if rows else None
