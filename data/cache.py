"""
==============================================================================
Crypto Signal Bot - Caching System
==============================================================================
نظام تخزين مؤقت ذكي لتقليل طلبات API المتكررة

الميزات:
- TTL (Time-To-Live) لكل عنصر
- Thread-safe
- تنظيف تلقائي للعناصر المنتهية
- إحصائيات الاستخدام
==============================================================================
"""

import time
import threading
from typing import Any, Optional, Dict
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)


class CacheItem:
    """عنصر واحد في الـ Cache"""
    
    def __init__(self, value: Any, ttl_seconds: float, created_at: Optional[float] = None):
        self.value = value
        self.ttl_seconds = ttl_seconds
        self.created_at = created_at or time.monotonic()
        self.access_count = 0
    
    @property
    def is_expired(self) -> bool:
        """هل العنصر منتهي الصلاحية؟"""
        return (time.monotonic() - self.created_at) > self.ttl_seconds
    
    @property
    def remaining_ttl(self) -> float:
        """الوقت المتبقي قبل الانتهاء"""
        remaining = self.ttl_seconds - (time.monotonic() - self.created_at)
        return max(0.0, remaining)


class DataCache:
    """
    نظام تخزين مؤقت ذكي
    
    الاستخدام:
        cache = DataCache(default_ttl=60.0)
        
        # تخزين
        cache.set("btc_1h_klines", data, ttl=30.0)
        
        # استرجاع
        data = cache.get("btc_1h_klines")
        
        # فحص الوجود
        if cache.has("btc_1h_klines"):
            data = cache.get("btc_1h_klines")
    """
    
    def __init__(self, default_ttl: float = 60.0, max_size: int = 1000):
        """
        تهيئة الـ Cache
        
        Args:
            default_ttl: الوقت الافتراضي بالثواني قبل انتهاء الصلاحية
            max_size: الحد الأقصى لعدد العناصر
        """
        self.default_ttl = default_ttl
        self.max_size = max_size
        
        self._cache: Dict[str, CacheItem] = {}
        self._lock = threading.Lock()
        
        # Statistics
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        
        logger.info(f"💾 DataCache initialized: TTL={default_ttl}s, MaxSize={max_size}")
    
    def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[float] = None,
    ) -> None:
        """
        تخزين عنصر في الـ Cache
        
        Args:
            key: مفتاح العنصر
            value: القيمة المراد تخزينها
            ttl: الوقت بالثواني قبل الانتهاء (None = default_ttl)
        """
        if ttl is None:
            ttl = self.default_ttl
        
        with self._lock:
            # تنظيف إذا وصلنا للحد الأقصى
            if len(self._cache) >= self.max_size:
                self._cleanup_expired()
            
            # إذا لا يزال ممتلئاً، نحذف أقدم عنصر
            if len(self._cache) >= self.max_size:
                self._evict_oldest()
            
            self._cache[key] = CacheItem(value=value, ttl_seconds=ttl)
        
        logger.debug(f"💾 Cache SET: {key} (TTL: {ttl}s)")
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        استرجاع عنصر من الـ Cache
        
        Args:
            key: مفتاح العنصر
            default: القيمة الافتراضية إذا لم يوجد
        
        Returns:
            القيمة المخزنة أو default
        """
        with self._lock:
            item = self._cache.get(key)
            
            if item is None:
                self.misses += 1
                return default
            
            if item.is_expired:
                del self._cache[key]
                self.misses += 1
                return default
            
            item.access_count += 1
            self.hits += 1
            return item.value
    
    def has(self, key: str) -> bool:
        """فحص وجود عنصر صالح في الـ Cache"""
        with self._lock:
            item = self._cache.get(key)
            if item is None:
                return False
            if item.is_expired:
                del self._cache[key]
                return False
            return True
    
    def delete(self, key: str) -> bool:
        """حذف عنصر من الـ Cache"""
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False
    
    def clear(self) -> None:
        """مسح جميع العناصر"""
        with self._lock:
            count = len(self._cache)
            self._cache.clear()
            logger.info(f"💾 Cache cleared: {count} items removed")
    
    def _cleanup_expired(self) -> None:
        """تنظيف العناصر المنتهية"""
        expired_keys = [key for key, item in self._cache.items() if item.is_expired]
        for key in expired_keys:
            del self._cache[key]
        
        if expired_keys:
            logger.debug(f"💾 Cache cleanup: {len(expired_keys)} expired items removed")
    
    def _evict_oldest(self) -> None:
        """حذف أقدم عنصر"""
        if not self._cache:
            return
        
        oldest_key = min(self._cache.keys(), key=lambda k: self._cache[k].created_at)
        del self._cache[oldest_key]
        self.evictions += 1
        logger.debug(f"💾 Cache eviction: {oldest_key}")
    
    def get_stats(self) -> dict:
        """إحصائيات الـ Cache"""
        with self._lock:
            active_items = sum(1 for item in self._cache.values() if not item.is_expired)
            
            return {
                "total_items": len(self._cache),
                "active_items": active_items,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
                "hit_rate": round(self.hits / max(1, self.hits + self.misses) * 100, 2),
            }
    
    def get_cache_key(self, *parts: str) -> str:
        """إنشاء مفتاح cache من عدة أجزاء"""
        return ":".join(str(p) for p in parts)


# TTL الافتراضية لأنواع البيانات المختلفة
class CacheTTL:
    """أوقات الصلاحية الافتراضية لكل نوع بيانات"""
    
    # Klines (OHLCV) - تعتمد على الإطار الزمني
    KLINES_15M = 60.0       # 1 دقيقة
    KLINES_1H = 120.0       # 2 دقيقة
    KLINES_4H = 300.0       # 5 دقائق
    KLINES_1D = 900.0       # 15 دقيقة
    KLINES_1W = 3600.0      # ساعة واحدة
    
    # Ticker 24h
    TICKER_24H = 30.0       # 30 ثانية
    
    # Exchange Info
    EXCHANGE_INFO = 3600.0  # 1 ساعة
    
    # Fear & Greed
    FEAR_GREED = 3600.0     # 1 ساعة
    
    # BTC Dominance
    BTC_DOMINANCE = 300.0   # 5 دقائق
    
    # Order Book (Spread)
    ORDER_BOOK = 10.0       # 10 ثواني


# إنشاء Cache افتراضي
DEFAULT_CACHE = DataCache(default_ttl=60.0, max_size=500)
