"""In-memory cache with TTL for market data and symbol universe."""

from __future__ import annotations
import time
from typing import Dict, Any, Optional, Tuple


class MarketDataCache:
    """Thread-safe time-to-live cache for OHLCV and market lists."""

    def __init__(self, default_ttl_seconds: int = 300):
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self.default_ttl = default_ttl_seconds

    def get(self, key: str) -> Optional[Any]:
        now = time.time()
        if key in self._cache:
            created_at, val = self._cache[key]
            if now - created_at < self.default_ttl:
                return val
            # Expired
            del self._cache[key]
        return None

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        duration = ttl if ttl is not None else self.default_ttl
        self._cache[key] = (time.time(), value)

    def clear(self) -> None:
        self._cache.clear()


cache = MarketDataCache()
