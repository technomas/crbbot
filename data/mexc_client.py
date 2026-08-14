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

الأطر الزمنية المستخدمة (جميعها أصلية على MEXC):
- 15m (15 دقيقة)
- 1h → يتم إرسالها كـ "60m" لـ MEXC
- 4h (4 ساعات)
- 1d (يومي)
- 1W (أسبوعي)

ملاحظات:
- لا يحتاج API Key للبيانات العامة
- Rate Limit: 12 requests/second
- Max klines per request: 1000
- جميع الأطر أصلية (لا يوجد تجميع)

آخر تحديث: المرحلة الرابعة (Native Timeframes)
==============================================================================
"""

import time
import requests
from typing import List, Dict, Optional, Any
from datetime import datetime, timezone
from urllib.parse import urlencode
import logging

try:
    from data.rate_limiter import RateLimiter, DEFAULT_RATE_LIMITERS
    from data.cache import DataCache, CacheTTL, DEFAULT_CACHE
    from data.validator import DataValidator, DEFAULT_VALIDATOR
except ImportError:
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
        klines = client.get_klines("BTCUSDT", "1h", limit=500)
        ticker = client.get_ticker_24h("BTCUSDT")
        depth = client.get_order_book("BTCUSDT", limit=20)
    """

    # إعدادات API
    BASE_URL = "https://api.mexc.com"
    API_PREFIX = "/api/v3"

    # الأطر الزمنية المتاحة على MEXC
    AVAILABLE_INTERVALS = ["1m", "5m", "15m", "30m", "60m", "4h", "1d", "1W", "1M"]

    # تحويل الأطر الزمنية المطلوبة إلى صيغة MEXC
    # ملاحظة: جميع الأطر أصلية على MEXC ما عدا 1h التي يتم إرسالها كـ "60m"
    INTERVAL_MAP = {
        "15m": "15m",
        "1h": "60m",     # MEXC يستخدم "60m" بدلاً من "1h"
        "4h": "4h",
        "1d": "1d",
        "1W": "1W",      # أسبوعي (أصلي على MEXC)
    }

    def __init__(
        self,
        rate_limiter: Optional[RateLimiter] = None,
        cache: Optional[DataCache] = None,
        validator: Optional[DataValidator] = None,
        timeout: int = 30,
        max_retries: int = 3,
    ):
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

        logger.info("MEXC Client initialized")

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
        """تنفيذ طلب HTTP مع Rate Limiting و Caching و Retry"""
        url = f"{self.BASE_URL}{self.API_PREFIX}{endpoint}"

        # إنشاء cache key
        cache_key = None
        if use_cache:
            params_str = urlencode(params or {})
            cache_key = self.cache.get_cache_key("mexc", endpoint, params_str)

            # فحص الـ cache
            cached_data = self.cache.get(cache_key)
            if cached_data is not None:
                logger.debug(f"Cache HIT: {endpoint}")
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
                    logger.warning(f"MEXC Rate Limit hit. Waiting {retry_after}s...")
                    time.sleep(retry_after)
                    continue

                # فحص الأخطاء
                if response.status_code != 200:
                    error_msg = response.text[:200]
                    raise MEXCClientError(f"HTTP {response.status_code}: {error_msg}")

                # تحليل الاستجابة
                data = response.json()

                # تخزين في الـ cache
                if use_cache and cache_key:
                    ttl = cache_ttl or 60.0
                    self.cache.set(cache_key, data, ttl=ttl)

                logger.debug(f"API request successful: {endpoint}")
                return data

            except requests.exceptions.Timeout:
                last_error = f"Request timeout after {self.timeout}s"
                logger.warning(f"Timeout (attempt {attempt + 1}/{self.max_retries})")

            except requests.exceptions.ConnectionError:
                last_error = "Connection error"
                logger.warning(f"Connection error (attempt {attempt + 1}/{self.max_retries})")

            except requests.exceptions.RequestException as e:
                last_error = str(e)
                logger.warning(f"Request error (attempt {attempt + 1}/{self.max_retries}): {e}")

            except MEXCClientError:
                raise

            except Exception as e:
                last_error = str(e)
                logger.error(f"Unexpected error: {e}")

            # Exponential Backoff
            if attempt < self.max_retries - 1:
                wait_time = 2 ** (attempt + 1)
                logger.info(f"Retrying in {wait_time}s...")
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
            interval: الإطار الزمني ("15m", "1h", "4h", "1d", "1W")
            limit: عدد الشموع (max 1000)
            start_time: وقت البداية (Unix timestamp ms) - اختياري
            end_time: وقت النهاية (Unix timestamp ms) - اختياري
            use_cache: هل نستخدم الـ cache؟

        Returns:
            قائمة الشموع: [[timestamp, open, high, low, close, volume], ...]
        
        Note:
            - جميع الأطر أصلية على MEXC (لا يوجد تجميع)
            - الإطار 1h يتم إرساله كـ "60m" لـ MEXC
            - الحد الأقصى للشموع في الطلب الواحد: 1000
        """
        # التحقق من صحة الإطار الزمني
        if interval not in self.INTERVAL_MAP:
            logger.warning(
                f"Unknown interval '{interval}'. "
                f"Supported: {list(self.INTERVAL_MAP.keys())}"
            )

        # تحويل الإطار الزمني لصيغة MEXC
        mexc_interval = self.INTERVAL_MAP.get(interval, interval)

        # حساب cache TTL بناءً على الإطار الزمني
        ttl_map = {
            "15m": CacheTTL.KLINES_15M,
            "1h": CacheTTL.KLINES_1H,
            "4h": CacheTTL.KLINES_4H,
            "1d": CacheTTL.KLINES_1D,
            "1W": CacheTTL.KLINES_1W,
        }
        cache_ttl = ttl_map.get(interval, 60.0)

        # بناء المعاملات (الحد الأقصى 1000 شمعة على MEXC)
        params = {
            "symbol": symbol,
            "interval": mexc_interval,
            "limit": min(limit, 1000),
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
        # MEXC format: [openTime, open, high, low, close, volume, closeTime, ...]
        # نحن نحتاج: [timestamp, open, high, low, close, volume]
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

        logger.info(f"Fetched {len(klines)} klines for {symbol} ({interval})")

        return klines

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
            - إذا تم تحديد symbol: dict بمعلومات العملة
            - إذا لم يتم: list بـ dicts لجميع العملات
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

        # إذا طلبنا عملة واحدة، نعيد dict مباشرة
        if symbol and isinstance(data, list) and len(data) == 1:
            return data[0]

        return data

    def get_exchange_info(
        self,
        symbol: Optional[str] = None,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        """جلب معلومات المنصة ( Exchange Info)"""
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
            {
                "bids": [[price, qty], ...],
                "asks": [[price, qty], ...],
            }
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
            الـ Spread كنسبة مئوية، أو None في حالة الفشل
        
        Example:
            spread = client.get_spread("BTCUSDT")
            # => 0.0125 (= 0.0125%)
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
            logger.warning(f"Failed to calculate spread for {symbol}: {e}")
            return None

    def get_all_symbols(self) -> List[str]:
        """
        جلب جميع رموز التداول النشطة (أزواج USDT فقط)
        
        Returns:
            قائمة بالرموز مثل ["BTCUSDT", "ETHUSDT", ...]
        """
        try:
            info = self.get_exchange_info(use_cache=True)
            symbols = info.get("symbols", [])

            # فلترة الأزواج النشطة فقط (status = "1") وأزواج USDT
            active_symbols = [
                s["symbol"] for s in symbols
                if str(s.get("status")) == "1"
                and s.get("quoteAsset") == "USDT"
            ]

            logger.info(f"Found {len(active_symbols)} active USDT pairs")
            return active_symbols

        except Exception as e:
            logger.error(f"Failed to get symbols: {e}")
            return []

    def get_latest_price(self, symbol: str) -> Optional[float]:
        """
        جلب آخر سعر لعملة معينة (اختصار لـ ticker)
        
        Args:
            symbol: رمز العملة
        
        Returns:
            السعر الحالي أو None
        """
        try:
            ticker = self.get_ticker_24h(symbol, use_cache=True)
            if isinstance(ticker, dict):
                return float(ticker.get("lastPrice", 0))
            return None
        except Exception as e:
            logger.warning(f"Failed to get latest price for {symbol}: {e}")
            return None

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
        logger.info("MEXC Client session closed")

    def __enter__(self):
        """دعم استخدام with statement"""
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
    print("🔌 MEXC Client - Test (Native Timeframes)")
    print("=" * 70)

    client = MEXCClient()

    try:
        # Test 1: Server Time
        print("\n📊 Test 1: Server Time")
        server_time = client.get_server_time()
        print(f"   Server Time: {server_time}")
        print(f"   Human Readable: {datetime.fromtimestamp(server_time / 1000, tz=timezone.utc)}")

        # Test 2: Klines across all timeframes (BTC)
        print("\n📊 Test 2: Klines Across All Timeframes (BTCUSDT)")
        timeframes_to_test = [
            ("15m", 10),
            ("1h", 10),
            ("4h", 10),
            ("1d", 10),
            ("1W", 10),
        ]
        
        for tf, limit in timeframes_to_test:
            try:
                klines = client.get_klines("BTCUSDT", tf, limit=limit)
                status = "✅" if klines else "❌"
                print(f"   {status} {tf:>3}: {len(klines)} candles")
                
                if klines:
                    last = klines[-1]
                    print(f"      Last: O={last[1]:.2f} H={last[2]:.2f} L={last[3]:.2f} C={last[4]:.2f}")
            except Exception as e:
                print(f"   ❌ {tf}: Error - {e}")

        # Test 3: Ticker 24h
        print("\n📊 Test 3: Ticker 24h (BTCUSDT)")
        ticker = client.get_ticker_24h("BTCUSDT")
        if isinstance(ticker, dict):
            print(f"   Last Price: ${float(ticker.get('lastPrice', 0)):,.2f}")
            print(f"   24h Change: {float(ticker.get('priceChangePercent', 0)):+.2f}%")
            print(f"   24h High: ${float(ticker.get('highPrice', 0)):,.2f}")
            print(f"   24h Low: ${float(ticker.get('lowPrice', 0)):,.2f}")
            print(f"   24h Volume: {float(ticker.get('quoteVolume', 0)):,.0f} USDT")

        # Test 4: Spread
        print("\n📊 Test 4: Spread (BTCUSDT)")
        spread = client.get_spread("BTCUSDT")
        if spread is not None:
            print(f"   Spread: {spread:.4f}%")
            if spread < 0.05:
                print(f"   ✅ Excellent spread")
            elif spread < 0.1:
                print(f"   ✅ Good spread")
            else:
                print(f"   ⚠️ Wide spread")

        # Test 5: Latest Price
        print("\n📊 Test 5: Latest Price (ETHUSDT)")
        price = client.get_latest_price("ETHUSDT")
        if price:
            print(f"   ETH Price: ${price:,.2f}")

        # Test 6: All Symbols Count
        print("\n📊 Test 6: Available Symbols")
        symbols = client.get_all_symbols()
        print(f"   Total active USDT pairs: {len(symbols)}")
        
        # عرض أشهر 5 عملات
        popular = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]
        for sym in popular:
            found = "✅" if sym in symbols else "❌"
            print(f"   {found} {sym}")

        # Test 7: Statistics
        print("\n📊 Test 7: Statistics")
        stats = client.get_stats()
        print(f"   Total Requests: {stats['total_requests']}")
        print(f"   Failed Requests: {stats['failed_requests']}")
        print(f"   Success Rate: {stats['success_rate']}%")
        print(f"   Cache Stats: {stats['cache_stats']}")

        print("\n" + "=" * 70)
        print("✅ All tests completed!")
        print("=" * 70)

    except MEXCClientError as e:
        print(f"\n❌ MEXC Client Error: {e}")

    except Exception as e:
        print(f"\n❌ Unexpected Error: {e}")
        import traceback
        traceback.print_exc()

    finally:
        client.close()
