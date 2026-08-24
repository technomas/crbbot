"""
Small in-process TTL cache for market responses.
"""

from __future__ import annotations
import time


class TTLCache:
    def __init__(self, ttl_seconds=10):
        self.ttl=ttl_seconds
        self._items={}

    def get(self,key):
        item=self._items.get(key)
        if not item:
            return None
        value,expires=item
        if time.monotonic() >= expires:
            self._items.pop(key,None)
            return None
        return value

    def set(self,key,value):
        self._items[key]=(value,time.monotonic()+self.ttl)

    def clear(self):
        self._items.clear()


# Legacy names used by the Phase 4 manager.
DataCache = TTLCache
CacheTTL = int
DEFAULT_CACHE = TTLCache(30)
