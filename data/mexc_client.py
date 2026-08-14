"""
==============================================================================
Crypto Signal Bot - MEXC API Client
==============================================================================
عميل MEXC Public API v3 لجلب بيانات السوق

الـ Endpoints المستخدمة:
- GET /api/v3/klines       → OHLCV candlesticks
- GET /api/v3/ticker/24hr  → 24h price statistics
- GET /api/v3/exchangeInfo → Exchange information
- GET /api/v3/depth        → Order book
- GET /api/v3/time         → Server time

ملاحظات:
- لا يحتاج API Key للبيانات العامة
- Rate Limit: 12 requests/second
- Max klines per request: 1000
- 12h interval غير متوفر → نحسبه من 4h
==============================================================================
"""

import time
import requests
from typing import List, Dict, Optional, Any, Tuple
from datetime import datetime, timezone
from urllib.parse import urlencode
import logging

# استيراد مكونات طبقة البيانات
try:
    from data.rate_limiter import RateLimiter, DEFAULT_RATE_LIMITERS
    from data.cache import DataCache, CacheTTL, DEFAULT_CACHE
    from data.validator import DataValidator, DEFAULT_VALIDATOR
except ImportError:
    # Fallback للتشغيل المستقل
    from rate_limiter import RateLimiter, DEFAULT_RATE_LIMITERS
    from cache import DataCache, CacheTTL, DEFAULT_CACHE
    from validator import DataValidator, DEFAULT_VALIDATOR

logger = logging.getLogger(__name__)


class MEXCClientError(Exception):
    """خطأ في MEXC Client"""
    pass


class MEXCRateLimitError(MEXCClientError):
    """خطأ تجاوز Rate Limit"""
    pass


class MEXCClient:
    """
    عميل MEXC Public API v3
    
    الاستخدام:
        client = MEXCClient()
        
        # جلب klines
        klines = client.get_klines("BTCUSDT", "1h", limit=500)
        
        # جلب ticker
        ticker = client.get_ticker_24h("BTCUSDT")
        
        # جلب order book
        depth = client.get_order_book("BTCUSDT", limit=20)
    """
    
    # إعدادات API
    BASE_URL = "https://api.mexc.com"
    API_PREFIX = "/api/v3"
    
    # Fallback URLs (في حال حظر URL الرئيسي)
    FALLBACK_URLS = [
        "https://api.mexc.com",
        "https://api.mexc.com",  # يمكن إضافة mirrors لاحقاً
    ]
    
    # الأطر الزمنية المتاحة على MEXC
    AVAILABLE_INTERVALS = ["1m", "5m", "15m", "30m", "60m", "4h", "1d", "1W", "1M"]
    
    # تحويل الأطر الزمنية المطلوبة إلى صيغة MEXC
    INTERVAL_MAP = {
        "15m": "15m",
        "1h": "60m",     # MEXC يستخدم "60m" بدلاً من "1h"
        "4h": "4h",
        "12h": "4h",     # سنحسب 12h من 4h
        "1d": "1d",
    }
    
    def __init__(
        self,
        rate_limiter: Optional[RateLimiter] = None,
        cache: Optional[DataCache] = None,
        validator: Optional[DataValidator] = None,
        timeout: int = 30,
        max_retries: int = 3,
    ):
        """
        تهيئة MEXC Client
        
        Args:
            rate_limiter: Rate Limiter (اختياري)
            cache: Data Cache (اختياري)
            validator: Data Validator (اختياري)
            timeout: وقت الانتظار للطلبات بالثواني
            max_retries: عدد المحاولات عند الفشل
        """
        self.rate_limiter = rate_limiter or DEFAULT_RATE_LIMITERS.get_limiter("mexc")
        self.cache = cache or DEFAULT_CACHE
        self.validator = validator or DEFAULT_VALIDATOR
        
        self.timeout = timeout
        self.max_retries = max_retries
        
        # Session للطلبات المتكررة
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "CryptoSignalBot/1.0",
            "Accept": "application/json",
        })
        
        # Statistics
        self.total_requests = 0
        self.failed_requests = 0
        
        logger.info("🔌 MEXC Client initialized")
    
    # ─────────────────────────────────────────────────────────────────────
    # HTTP Request Helper
    # ─────────────────────────────────────────────────────────────────────
    
    def _make_request(
        self,
        endpoint: str,
        params: Optional[Dict] = None,
        use_cache: bool = True,
        cache_ttl: Optional[float] = None,
    ) -> Any:
        """
        تنفيذ طلب HTTP مع Rate Limiting و Caching و Retry
        
        Args:
            endpoint: الـ endpoint (مثل "/klines")
            params: معاملات الطلب
            use_cache: هل نستخدم الـ cache؟
            cache_ttl: وقت الصلاحية للـ cache
        
        Returns:
            البيانات المسترجعة
        
        Raises:
            MEXCClientError: في حالة الفشل بعد كل المحاولات
        """
        # بناء URL
        url = f"{self.BASE_URL}{self.API_PREFIX}{endpoint}"
        
        # إنشاء cache key
        cache_key = None
        if use_cache:
            params_str = urlencode(params or {})
            cache_key = self.cache.get_cache_key("mexc", endpoint, params_str)
            
            # فحص الـ cache
            cached_data = self.cache.get(cache_key)
            if cached_data is not None:
                logger.debug(f"📦 Cache HIT: {endpoint}")
                return cached_data
        
        # Rate Limiting
        if self.rate_limiter:
            self.rate_limiter.acquire(timeout=30.0)
        
        # تنفيذ الطلب مع Retry
        last_error = None
        
        for attempt in range(self.max_retries):
            try:
                self.total_requests += 1
                
                response = self.session.get(
                    url,
                    params=params,
                    timeout=self.timeout,
                )
                
                # فحص Rate Limit
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 60))
                    logger.warning(
                        f"⚠️ MEXC Rate Limit hit. Waiting {retry_after}s..."
                    )
                    time.sleep(retry_after)
                    continue
                
                # فحص الأخطاء
                if response.status_code != 200:
                    error_msg = response.text[:200]
                    raise MEXCClientError(
                        f"HTTP {response.status_code}: {error_msg}"
                    )
                
                # تحليل الاستجابة
                data = response.json()
                
                # تخزين في الـ cache
                if use_cache and cache_key:
                    ttl = cache_ttl or 60.0
                    self.cache.set(cache_key, data, ttl=ttl)
                
                logger.debug(f"✅ API request successful: {endpoint}")
                return data
            
            except requests.exceptions.Timeout:
                last_error = f"Request timeout after {self.timeout}s"
                logger.warning(f"⏰ Timeout (attempt {attempt + 1}/{self.max_retries})")
            
            except requests.exceptions.ConnectionError:
                last_error = "Connection error"
                logger.warning(f"🔌 Connection error (attempt {attempt + 1}/{self.max_retries})")
            
            except requests.exceptions.RequestException as e:
                last_error = str(e)
                logger.warning(f"❌ Request error (attempt {attempt + 1}/{self.max_retries}): {e}")
            
            except MEXCClientError:
                raise
            
            except Exception as e:
                last_error = str(e)
                logger.error(f"❌ Unexpected error: {e}")
            
            # Exponential Backoff
            if attempt < self.max_retries - 1:
                wait_time = 2 ** (attempt + 1)  # 2, 4, 8 ثواني
                logger.info(f"⏳ Retrying in {wait_time}s...")
                time.sleep(wait_time)
        
        # فشل بعد كل المحاولات
        self.failed_requests += 1
        raise MEXCClientError(
            f"Request failed after {self.max_retries} attempts: {last_error}"
        )
    
    # ─────────────────────────────────────────────────────────────────────
    # Public API Methods
    # ─────────────────────────────────────────────────────────────────────
    
    def get_klines(
        self,
        symbol: str,
        interval: str,
        limit: int = 500,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        use_cache: bool = True,
    ) -> List[List]:
        """
        جلب بيانات OHLCV (Klines)
        
        Args:
            symbol: رمز العملة (مثل "BTCUSDT")
            interval: الإطار الزمني ("15m", "1h", "4h", "12h", "1d")
            limit: عدد الشموع (max 1000)
            start_time: وقت البداية (Unix timestamp ms)
            end_time: وقت النهاية (Unix timestamp ms)
            use_cache: هل نستخدم الـ cache؟
        
        Returns:
            قائمة الشموع: [[timestamp, open, high, low, close, volume], ...]
        """
        # ── [إصلاح 12h] ─────────────────────────────────────────────
                # MEXC لا يوفر 12h مباشرة، نحسبه من 4h
                        # كل 3 شموع 4h = شمعة 12h واحدة
                                # لذلك نطلب 3 أضعاف الشموع المطلوبة (بحد أقصى 1000)
                                        actual_limit = limit
                                                if interval == "12h":
                                                            actual_limit = min(limit * 3, 1000)
                                                                    # ─────────────────────────────────────────────────────────────
                                                                            
                                                                                    # تحويل الإطار الزمني لصيغة MEXC
                                                                                            mexc_interval = self.INTERVAL_MAP.get(interval, interval)
        
        # حساب cache TTL بناءً على الإطار الزمني
        ttl_map = {
            "15m": CacheTTL.KLINES_15M,
            "1h": CacheTTL.KLINES_1H,
            "4h": CacheTTL.KLINES_4H,
            "12h": CacheTTL.KLINES_12H,
            "1d": CacheTTL.KLINES_1D,
        }
        cache_ttl = ttl_map.get(interval, 60.0)
        
        # بناء المعاملات
        params = {
            "symbol": symbol,
            "interval": mexc_interval,
            "limit": min(actual_limit, 1000),
        }
        
        if start_time:
            params["startTime"] = start_time
        
        if end_time:
            params["endTime"] = end_time
        
        # تنفيذ الطلب
        raw_data = self._make_request(
            "/klines",
            params=params,
            use_cache=use_cache,
            cache_ttl=cache_ttl,
        )
        
        # تحويل البيانات لصيغة موحدة
        # MEXC format: [openTime, open, high, low, close, volume, closeTime, quoteVolume, count, ...]
        # نريد: [timestamp, open, high, low, close, volume]
        klines = []
        for candle in raw_data:
            if len(candle) >= 6:
                klines.append([
                    int(candle[0]),       # timestamp
                    float(candle[1]),     # open
                    float(candle[2]),     # high
                    float(candle[3]),     # low
                    float(candle[4]),     # close
                    float(candle[5]),     # volume
                ])
        
        # إذا كان المطلوب 12h، نحسبه من 4h
        if interval == "12h" and mexc_interval == "4h":
            klines = self._aggregate_to_12h(klines)
        
        logger.info(
            f"📊 Fetched {len(klines)} klines for {symbol} ({interval})"
        )
        
        return klines
    
    def _aggregate_to_12h(self, klines_4h: List[List]) -> List[List]:
        """
        تجميع شموع 4H إلى شموع 12H
        
        كل 3 شموع 4H = شمعة 12H واحدة
        
        Args:
            klines_4h: شموع 4H
        
        Returns:
            شموع 12H
        """
        if len(klines_4h) < 3:
            return klines_4h
        
        klines_12h = []
        
        # تجميع كل 3 شموع
        for i in range(0, len(klines_4h) - 2, 3):
            group = klines_4h[i:i + 3]
            
            if len(group) == 3:
                aggregated = [
                    group[0][0],           # timestamp (أول شمعة)
                    group[0][1],           # open (أول شمعة)
                    max(c[2] for c in group),  # high (أعلى)
                    min(c[3] for c in group),  # low (أدنى)
                    group[-1][4],          # close (آخر شمعة)
                    sum(c[5] for c in group),  # volume (المجموع)
                ]
                klines_12h.append(aggregated)
        
        logger.debug(
            f"📊 Aggregated {len(klines_4h)} 4H candles → {len(klines_12h)} 12H candles"
        )
        
        return klines_12h
    
    def get_ticker_24h(
        self,
        symbol: Optional[str] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """
        جلب بيانات Ticker 24h
        
        Args:
            symbol: رمز العملة (None = جميع العملات)
            use_cache: هل نستخدم الـ cache؟
        
        Returns:
            بيانات الـ ticker
        """
        params = {}
        if symbol:
            params["symbol"] = symbol
        
        data = self._make_request(
            "/ticker/24hr",
            params=params,
            use_cache=use_cache,
            cache_ttl=CacheTTL.TICKER_24H,
        )
        
        # إذا طلبنا عملة واحدة، نعيد dict
        if symbol and isinstance(data, list) and len(data) == 1:
            return data[0]
        
        return data
    
    def get_exchange_info(
        self,
        symbol: Optional[str] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """
        جلب معلومات المنصة
        
        Args:
            symbol: رمز العملة (اختياري)
            use_cache: هل نستخدم الـ cache؟
        
        Returns:
            معلومات المنصة
        """
        params = {}
        if symbol:
            params["symbol"] = symbol
        
        return self._make_request(
            "/exchangeInfo",
            params=params,
            use_cache=use_cache,
            cache_ttl=CacheTTL.EXCHANGE_INFO,
        )
    
    def get_order_book(
        self,
        symbol: str,
        limit: int = 20,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """
        جلب Order Book
        
        Args:
            symbol: رمز العملة
            limit: عدد المستويات (5, 10, 20, 50, 100, 500)
            use_cache: هل نستخدم الـ cache؟
        
        Returns:
            Order book: {"bids": [[price, qty]], "asks": [[price, qty]]}
        """
        params = {
            "symbol": symbol,
            "limit": limit,
        }
        
        return self._make_request(
            "/depth",
            params=params,
            use_cache=use_cache,
            cache_ttl=CacheTTL.ORDER_BOOK,
        )
    
    def get_server_time(self) -> int:
        """
        جلب وقت الخادم
        
        Returns:
            Unix timestamp بالمللي ثانية
        """
        data = self._make_request("/time", use_cache=False)
        return int(data.get("serverTime", 0))
    
    def get_spread(self, symbol: str) -> Optional[float]:
        """
        حساب الـ Spread كنسبة مئوية
        
        Args:
            symbol: رمز العملة
        
        Returns:
            الـ spread كنسبة مئوية، أو None في حالة الفشل
        """
        try:
            order_book = self.get_order_book(symbol, limit=5)
            
            bids = order_book.get("bids", [])
            asks = order_book.get("asks", [])
            
            if not bids or not asks:
                return None
            
            best_bid = float(bids[0][0])
            best_ask = float(asks[0][0])
            
            if best_bid <= 0:
                return None
            
            spread_percent = ((best_ask - best_bid) / best_bid) * 100
            return spread_percent
        
        except Exception as e:
            logger.warning(f"⚠️ Failed to calculate spread for {symbol}: {e}")
            return None
    
    def get_all_symbols(self) -> List[str]:
        """
        جلب جميع رموز التداول المتاحة
        
        Returns:
            قائمة الرموز (مثل ["BTCUSDT", "ETHUSDT", ...])
        """
        try:
            info = self.get_exchange_info(use_cache=True)
            symbols = info.get("symbols", [])
            
            # فلترة الأزواج النشطة فقط
            active_symbols = [
                s["symbol"] for s in symbols
                if s.get("status") == "1"  # 1 = active
                and s.get("quoteAsset") == "USDT"
            ]
            
            logger.info(f"📋 Found {len(active_symbols)} active USDT pairs")
            return active_symbols
        
        except Exception as e:
            logger.error(f"❌ Failed to get symbols: {e}")
            return []
    
    # ─────────────────────────────────────────────────────────────────────
    # Statistics & Cleanup
    # ─────────────────────────────────────────────────────────────────────
    
    def get_stats(self) -> dict:
        """إحصائيات العميل"""
        return {
            "total_requests": self.total_requests,
            "failed_requests": self.failed_requests,
            "success_rate": round(
                (self.total_requests - self.failed_requests) / max(1, self.total_requests) * 100,
                2
            ),
            "cache_stats": self.cache.get_stats() if self.cache else {},
            "rate_limiter_stats": self.rate_limiter.get_stats() if self.rate_limiter else {},
        }
    
    def close(self) -> None:
        """إغلاق الجلسة"""
        self.session.close()
        logger.info("🔌 MEXC Client session closed")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s"
    )
    
    print("=" * 70)
    print("🔌 MEXC Client - Test")
    print("=" * 70)
    
    client = MEXCClient()
    
    try:
        # Test 1: Server Time
        print("\n📊 Test 1: Server Time")
        server_time = client.get_server_time()
        print(f"   Server Time: {server_time}")
        print(f"   Human Readable: {datetime.fromtimestamp(server_time / 1000, tz=timezone.utc)}")
        
        # Test 2: Klines
        print("\n📊 Test 2: Klines (BTC/USDT 1H)")
        klines = client.get_klines("BTCUSDT", "1h", limit=10)
        print(f"   Fetched {len(klines)} candles")
        if klines:
            last = klines[-1]
            print(f"   Last candle: O={last[1]}, H={last[2]}, L={last[3]}, C={last[4]}")
        
        # Test 3: Ticker 24h
        print("\n📊 Test 3: Ticker 24h (BTC/USDT)")
        ticker = client.get_ticker_24h("BTCUSDT")
        if isinstance(ticker, dict):
            print(f"   Last Price: {ticker.get('lastPrice')}")
            print(f"   24h Change: {ticker.get('priceChangePercent')}%")
            print(f"   24h Volume: {ticker.get('quoteVolume')}")
        
        # Test 4: Spread
        print("\n📊 Test 4: Spread (BTC/USDT)")
        spread = client.get_spread("BTCUSDT")
        if spread is not None:
            print(f"   Spread: {spread:.4f}%")
        
        # Test 5: Cache Stats
        print("\n📊 Test 5: Statistics")
        stats = client.get_stats()
        print(f"   Total Requests: {stats['total_requests']}")
        print(f"   Success Rate: {stats['success_rate']}%")
        print(f"   Cache Hit Rate: {stats['cache_stats'].get('hit_rate', 0)}%")
        
        print("\n" + "=" * 70)
        print("✅ All tests completed!")
        print("=" * 70)
    
    except MEXCClientError as e:
        print(f"\n❌ MEXC Client Error: {e}")
    
    except Exception as e:
        print(f"\n❌ Unexpected Error: {e}")
    
    finally:
        client.close()
