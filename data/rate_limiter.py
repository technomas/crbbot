"""
==============================================================================
Crypto Signal Bot - Rate Limiter
==============================================================================
نظام تحديد معدل الطلبات لحماية APIs من الحظر

يستخدم Token Bucket Algorithm:
- كل ثانية تُضاف tokens جديدة
- كل طلب يستهلك token واحد
- إذا لم تتوفر tokens، ننتظر

MEXC Rate Limit: 12 requests/second
==============================================================================
"""

import time
import threading
from typing import Optional
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Rate Limiter باستخدام Token Bucket Algorithm
    
    الاستخدام:
        limiter = RateLimiter(max_requests=12, window_seconds=1.0)
        
        for request in requests:
            limiter.acquire()  # ينتظر إذا لزم الأمر
            make_request()
    """
    
    def __init__(
        self,
        max_requests: int = 12,
        window_seconds: float = 1.0,
        name: str = "default",
    ):
        """
        تهيئة Rate Limiter
        
        Args:
            max_requests: الحد الأقصى للطلبات في النافذة الزمنية
            window_seconds: حجم النافذة الزمنية بالثواني
            name: اسم الـ limiter للتسجيل
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.name = name
        
        # Token Bucket
        self.tokens = float(max_requests)
        self.max_tokens = float(max_requests)
        self.refill_rate = max_requests / window_seconds  # tokens per second
        
        # Thread safety
        self._lock = threading.Lock()
        self._last_refill = time.monotonic()
        
        # Statistics
        self.total_requests = 0
        self.total_waits = 0
        self.total_wait_time = 0.0
        
        logger.info(
            f"🔒 RateLimiter '{name}' initialized: "
            f"{max_requests} requests / {window_seconds}s"
        )
    
    def _refill(self) -> None:
        """إعادة ملء الـ tokens بناءً على الوقت المنقضي"""
        now = time.monotonic()
        elapsed = now - self._last_refill
        
        if elapsed > 0:
            new_tokens = elapsed * self.refill_rate
            self.tokens = min(self.max_tokens, self.tokens + new_tokens)
            self._last_refill = now
    
    def acquire(self, timeout: Optional[float] = None) -> bool:
        """
        الحصول على إذن لتنفيذ طلب
        
        Args:
            timeout: أقصى وقت للانتظار بالثواني (None = انتظار غير محدود)
        
        Returns:
            True إذا تم الحصول على الإذن، False إذا انتهى الوقت
        """
        start_time = time.monotonic()
        
        while True:
            with self._lock:
                self._refill()
                
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    self.total_requests += 1
                    return True
            
            # حساب وقت الانتظار
            with self._lock:
                wait_time = (1.0 - self.tokens) / self.refill_rate
            
            # فحص timeout
            if timeout is not None:
                elapsed = time.monotonic() - start_time
                if elapsed + wait_time > timeout:
                    logger.warning(
                        f"⏰ RateLimiter '{self.name}': Timeout after {elapsed:.2f}s"
                    )
                    return False
            
            # انتظار
            self.total_waits += 1
            self.total_wait_time += wait_time
            logger.debug(
                f"⏳ RateLimiter '{self.name}': Waiting {wait_time:.3f}s"
            )
            time.sleep(wait_time)
    
    def try_acquire(self) -> bool:
        """
        محاولة الحصول على إذن بدون انتظار
        
        Returns:
            True إذا توفر token، False إذا لم يتوفر
        """
        with self._lock:
            self._refill()
            
            if self.tokens >= 1.0:
                self.tokens -= 1.0
                self.total_requests += 1
                return True
            
            return False
    
    def get_stats(self) -> dict:
        """إحصائيات الـ Rate Limiter"""
        return {
            "name": self.name,
            "max_requests": self.max_requests,
            "window_seconds": self.window_seconds,
            "total_requests": self.total_requests,
            "total_waits": self.total_waits,
            "total_wait_time": round(self.total_wait_time, 3),
            "available_tokens": round(self.tokens, 2),
        }
    
    def reset(self) -> None:
        """إعادة تعيين الـ Rate Limiter"""
        with self._lock:
            self.tokens = self.max_tokens
            self._last_refill = time.monotonic()
            self.total_requests = 0
            self.total_waits = 0
            self.total_wait_time = 0.0


class MultiRateLimiter:
    """
    Rate Limiter متعدد المصادر
    
    يدير عدة Rate Limiters لمصادر مختلفة:
    - MEXC: 12 req/s
    - CoinGecko: 10 req/min
    - Alternative.me: 30 req/min
    """
    
    def __init__(self):
        self.limiters: dict[str, RateLimiter] = {}
    
    def add_limiter(
        self,
        name: str,
        max_requests: int,
        window_seconds: float,
    ) -> RateLimiter:
        """إضافة Rate Limiter جديد"""
        limiter = RateLimiter(
            max_requests=max_requests,
            window_seconds=window_seconds,
            name=name,
        )
        self.limiters[name] = limiter
        return limiter
    
    def get_limiter(self, name: str) -> Optional[RateLimiter]:
        """الحصول على Rate Limiter"""
        return self.limiters.get(name)
    
    def acquire(self, name: str, timeout: Optional[float] = None) -> bool:
        """الحصول على إذن من limiter معين"""
        limiter = self.limiters.get(name)
        if limiter:
            return limiter.acquire(timeout=timeout)
        return True  # إذا لم يوجد limiter، نسمح بالطلب
    
    def get_all_stats(self) -> dict:
        """إحصائيات جميع الـ limiters"""
        return {name: limiter.get_stats() for name, limiter in self.limiters.items()}


# إنشاء Rate Limiters الافتراضية
def create_default_rate_limiters() -> MultiRateLimiter:
    """إنشاء Rate Limiters الافتراضية لجميع المصادر"""
    multi = MultiRateLimiter()
    
    # MEXC: 12 requests/second
    multi.add_limiter("mexc", max_requests=12, window_seconds=1.0)
    
    # CoinGecko Free: 10-30 requests/minute
    multi.add_limiter("coingecko", max_requests=10, window_seconds=60.0)
    
    # Alternative.me: 30 requests/minute (تقديري)
    multi.add_limiter("alternative_me", max_requests=30, window_seconds=60.0)
    
    # Coinalyze: 10 requests/second (تقديري)
    multi.add_limiter("coinalyze", max_requests=10, window_seconds=1.0)
    
    return multi


# التصدير
DEFAULT_RATE_LIMITERS = create_default_rate_limiters()
