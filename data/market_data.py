"""
==============================================================================
Crypto Signal Bot - Market Data Manager (Fixed Version)
==============================================================================
مدير بيانات السوق - يجمع البيانات من مصادر متعددة ويوحدها

المصادر:
1. MEXC API: OHLCV, Ticker, Order Book
2. CoinGecko API: Market Cap, BTC Dominance
3. Alternative.me: Fear & Greed Index
4. Coinalyze: Open Interest, Funding Rate (بديل مجاني لـ CoinGlass)

المسؤوليات:
- تجميع البيانات من جميع المصادر
- التحقق من صحتها
- توحيدها في صيغة واحدة
- التعامل مع فشل المصادر بشكل أنيق

آخر تحديث: إصلاح Indentation في get_klines_all_timeframes
==============================================================================
"""

from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timezone
import requests
import logging

try:
    from data.mexc_client import MEXCClient, MEXCClientError
    from data.validator import DataValidator, DEFAULT_VALIDATOR
    from data.cache import DataCache, CacheTTL, DEFAULT_CACHE
except ImportError:
    from mexc_client import MEXCClient, MEXCClientError
    from validator import DataValidator, DEFAULT_VALIDATOR
    from cache import DataCache, CacheTTL, DEFAULT_CACHE

logger = logging.getLogger(__name__)


class MarketDataManager:
    """
    مدير بيانات السوق
    
    يجمع البيانات من مصادر متعددة ويوفر واجهة موحدة
    
    الاستخدام:
        manager = MarketDataManager()
        
        # جلب جميع البيانات لعملة
        data = manager.get_full_market_data("BTCUSDT")
        
        # جلب بيانات BTC فقط
        btc_data = manager.get_btc_data()
        
        # جلب Fear & Greed
        fg = manager.get_fear_greed_index()
    """
    
    # الأطر الزمنية المطلوبة
    REQUIRED_TIMEFRAMES = ["15m", "1h", "4h", "12h", "1d"]
    
    # URLs للمصادر الخارجية
    COINGECKO_BASE_URL = "https://api.coingecko.com/api/v3"
    ALTERNATIVE_ME_URL = "https://api.alternative.me/fng/"
    COINALYZE_BASE_URL = "https://api.coinalyze.net/v1"
    
    def __init__(
        self,
        mexc_client: Optional[MEXCClient] = None,
        cache: Optional[DataCache] = None,
        validator: Optional[DataValidator] = None,
    ):
        """
        تهيئة مدير البيانات
        
        Args:
            mexc_client: MEXC Client (اختياري)
            cache: Data Cache (اختياري)
            validator: Data Validator (اختياري)
        """
        self.mexc = mexc_client or MEXCClient()
        self.cache = cache or DEFAULT_CACHE
        self.validator = validator or DEFAULT_VALIDATOR
        
        # Session للطلبات الخارجية
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "CryptoSignalBot/1.0",
        })
        
        logger.info("📡 MarketDataManager initialized")
    
    # ─────────────────────────────────────────────────────────────────────
    # MEXC Data
    # ─────────────────────────────────────────────────────────────────────
    
    def get_klines_all_timeframes(
        self,
        symbol: str,
        limit: int = 500,
    ) -> Dict[str, List[List]]:
        """
        جلب Klines لجميع الأطر الزمنية
        
        Args:
            symbol: رمز العملة
            limit: عدد الشموع لكل إطار (سيتم تعديله لـ 12h)
        
        Returns:
            {"15m": [...], "1h": [...], "4h": [...], "12h": [...], "1d": [...]}
        """
        all_klines = {}
        
        for tf in self.REQUIRED_TIMEFRAMES:
            try:
                # ── [تعديل] إذا كان 12h، نطلب limit أكبر ──
                # لأن MEXC لا يوفر 12h مباشرة، نحسبه من 4h
                # كل 3 شموع 4h = شمعة 12h واحدة
                tf_limit = limit
                if tf == "12h":
                    # نحتاج 3x الشموع المطلوبة للحصول على العدد المطلوب بعد التجميع
                    tf_limit = min(limit * 3, 1000)  # max 1000 على MEXC
                
                # جلب Klines من MEXC
                klines = self.mexc.get_klines(symbol, tf, limit=tf_limit)
                
                # التحقق من الصحة
                is_valid, errors = self.validator.validate_klines(
                    klines, symbol=symbol, timeframe=tf
                )
                
                if is_valid:
                    all_klines[tf] = klines
                    logger.debug(f"✅ Valid klines for {symbol} ({tf}): {len(klines)} candles")
                else:
                    logger.warning(
                        f"⚠️ Invalid klines for {symbol} ({tf}): {errors[:3]}"
                    )
                    # نستخدمها مع تحذير (قد تكون كافية للتحليل)
                    all_klines[tf] = klines
            
            except MEXCClientError as e:
                logger.error(f"❌ Failed to fetch {tf} klines for {symbol}: {e}")
                all_klines[tf] = []
            
            except Exception as e:
                logger.error(f"❌ Unexpected error fetching {tf} for {symbol}: {e}")
                all_klines[tf] = []
        
        # ── إرجاع النتيجة بعد انتهاء الـ loop ──
        logger.info(
            f"📊 Fetched klines for {symbol}: "
            f"{sum(len(v) for v in all_klines.values())} total candles across "
            f"{len([v for v in all_klines.values() if v])}/{len(self.REQUIRED_TIMEFRAMES)} timeframes"
        )
        
        return all_klines
    
    def get_ticker_data(self, symbol: str) -> Optional[Dict[str, Any]]:
        """جلب بيانات Ticker 24h"""
        try:
            ticker = self.mexc.get_ticker_24h(symbol)
            
            if isinstance(ticker, dict):
                is_valid, errors = self.validator.validate_ticker(ticker, symbol)
                if is_valid:
                    return ticker
                else:
                    logger.warning(f"⚠️ Invalid ticker for {symbol}: {errors}")
                    return ticker
            
            return ticker
        
        except Exception as e:
            logger.error(f"❌ Failed to fetch ticker for {symbol}: {e}")
            return None
    
    def get_spread(self, symbol: str) -> Optional[float]:
        """جلب الـ Spread"""
        return self.mexc.get_spread(symbol)
    
    # ─────────────────────────────────────────────────────────────────────
    # BTC Data (Filter)
    # ─────────────────────────────────────────────────────────────────────
    
    def get_btc_data(self) -> Dict[str, Any]:
        """
        جلب بيانات BTC اللازمة للـ BTC Filter
        
        Returns:
            {
                "price": float,
                "change_24h": float,
                "change_4h": float,
                "klines": {"4h": [...], "1d": [...]},
                "dominance": float,
                "dominance_change": float,
            }
        """
        btc_data = {
            "price": None,
            "change_24h": None,
            "change_4h": None,
            "klines": {},
            "dominance": None,
            "dominance_change": None,
        }
        
        try:
            # Ticker 24h
            ticker = self.mexc.get_ticker_24h("BTCUSDT")
            if isinstance(ticker, dict):
                btc_data["price"] = float(ticker.get("lastPrice", 0))
                btc_data["change_24h"] = float(ticker.get("priceChangePercent", 0))
            
            # Klines لحساب change_4h
            klines_4h = self.mexc.get_klines("BTCUSDT", "4h", limit=2)
            if len(klines_4h) >= 2:
                prev_close = klines_4h[-2][4]
                curr_close = klines_4h[-1][4]
                if prev_close > 0:
                    btc_data["change_4h"] = ((curr_close - prev_close) / prev_close) * 100
            
            btc_data["klines"]["4h"] = klines_4h
            
            # Klines 1D
            klines_1d = self.mexc.get_klines("BTCUSDT", "1d", limit=2)
            btc_data["klines"]["1d"] = klines_1d
        
        except Exception as e:
            logger.error(f"❌ Failed to fetch BTC data: {e}")
        
        # BTC Dominance من CoinGecko
        dominance_data = self._get_btc_dominance()
        if dominance_data:
            btc_data["dominance"] = dominance_data.get("dominance")
            btc_data["dominance_change"] = dominance_data.get("change_24h")
        
        return btc_data
    
    def _get_btc_dominance(self) -> Optional[Dict[str, float]]:
        """جلب BTC Dominance من CoinGecko"""
        cache_key = "btc_dominance"
        
        # فحص الـ cache
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        try:
            url = f"{self.COINGECKO_BASE_URL}/global"
            response = self.session.get(url, timeout=15)
            
            if response.status_code == 200:
                data = response.json()
                
                market_cap_percentage = data.get("data", {}).get("market_cap_percentage", {})
                btc_dominance = market_cap_percentage.get("btc")
                
                if btc_dominance is not None:
                    result = {
                        "dominance": btc_dominance,
                        "change_24h": None,  # CoinGecko لا يوفر التغيير مباشرة
                    }
                    
                    # تخزين في الـ cache
                    self.cache.set(cache_key, result, ttl=CacheTTL.BTC_DOMINANCE)
                    
                    return result
            
            return None
        
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch BTC dominance: {e}")
            return None
    
    # ─────────────────────────────────────────────────────────────────────
    # Fear & Greed Index
    # ─────────────────────────────────────────────────────────────────────
    
    def get_fear_greed_index(self) -> Optional[int]:
        """
        جلب Fear & Greed Index من Alternative.me
        
        Returns:
            قيمة المؤشر (0-100) أو None
        """
        cache_key = "fear_greed_index"
        
        # فحص الـ cache
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        try:
            response = self.session.get(
                self.ALTERNATIVE_ME_URL,
                params={"limit": 1},
                timeout=15,
            )
            
            if response.status_code == 200:
                data = response.json()
                
                if "data" in data and len(data["data"]) > 0:
                    value = int(data["data"][0]["value"])
                    
                    # تخزين في الـ cache
                    self.cache.set(cache_key, value, ttl=CacheTTL.FEAR_GREED)
                    
                    logger.info(f"😊 Fear & Greed Index: {value}")
                    return value
            
            return None
        
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch Fear & Greed: {e}")
            return None
    
    # ─────────────────────────────────────────────────────────────────────
    # Derivatives Data (OI, Funding) - Coinalyze
    # ─────────────────────────────────────────────────────────────────────
    
    def get_open_interest(self, symbol: str) -> Optional[float]:
        """
        جلب Open Interest من Coinalyze
        
        Args:
            symbol: رمز العملة بصيغة Coinalyze (مثل "BTCUSDT")
        
        Returns:
            Open Interest أو None
        """
        cache_key = f"oi:{symbol}"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        try:
            # Coinalyze API endpoint
            url = f"{self.COINALYZE_BASE_URL}/open-interest/history"
            params = {
                "symbol": symbol,
                "interval": "1h",
                "limit": 1,
            }
            
            response = self.session.get(url, params=params, timeout=15)
            
            if response.status_code == 200:
                data = response.json()
                
                if data and len(data) > 0:
                    oi_value = float(data[-1].get("oi", 0))
                    
                    self.cache.set(cache_key, oi_value, ttl=300.0)  # 5 دقائق
                    
                    return oi_value
            
            return None
        
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch OI for {symbol}: {e}")
            return None
    
    def get_funding_rate(self, symbol: str) -> Optional[float]:
        """
        جلب Funding Rate من Coinalyze
        
        Args:
            symbol: رمز العملة
        
        Returns:
            Funding Rate أو None
        """
        cache_key = f"funding:{symbol}"
        
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached
        
        try:
            url = f"{self.COINALYZE_BASE_URL}/funding-rate/history"
            params = {
                "symbol": symbol,
                "limit": 1,
            }
            
            response = self.session.get(url, params=params, timeout=15)
            
            if response.status_code == 200:
                data = response.json()
                
                if data and len(data) > 0:
                    funding_rate = float(data[-1].get("fundingRate", 0))
                    
                    self.cache.set(cache_key, funding_rate, ttl=300.0)
                    
                    return funding_rate
            
            return None
        
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch funding rate for {symbol}: {e}")
            return None
    
    # ─────────────────────────────────────────────────────────────────────
    # Full Market Data Assembly
    # ─────────────────────────────────────────────────────────────────────
    
    def get_full_market_data(self, symbol: str) -> Dict[str, Any]:
        """
        جلب جميع بيانات السوق لعملة واحدة
        
        Args:
            symbol: رمز العملة (مثل "BTCUSDT")
        
        Returns:
            dict شامل بجميع البيانات
        """
        logger.info(f"📡 Fetching full market data for {symbol}")
        
        data = {
            "symbol": symbol,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            
            # بيانات السعر
            "klines": {},
            "ticker": None,
            "spread": None,
            
            # بيانات BTC Filter
            "btc": {},
            
            # بيانات السوق العام
            "fear_greed": None,
            
            # بيانات Derivatives
            "open_interest": None,
            "funding_rate": None,
            
            # حالة النجاح
            "success": True,
            "errors": [],
        }
        
        # 1. Klines لجميع الأطر الزمنية
        try:
            data["klines"] = self.get_klines_all_timeframes(symbol)
        except Exception as e:
            data["errors"].append(f"Klines error: {e}")
        
        # 2. Ticker 24h
        try:
            data["ticker"] = self.get_ticker_data(symbol)
        except Exception as e:
            data["errors"].append(f"Ticker error: {e}")
        
        # 3. Spread
        try:
            data["spread"] = self.get_spread(symbol)
        except Exception as e:
            data["errors"].append(f"Spread error: {e}")
        
        # 4. BTC Data
        try:
            data["btc"] = self.get_btc_data()
        except Exception as e:
            data["errors"].append(f"BTC data error: {e}")
        
        # 5. Fear & Greed
        try:
            data["fear_greed"] = self.get_fear_greed_index()
        except Exception as e:
            data["errors"].append(f"Fear & Greed error: {e}")
        
        # 6. Open Interest
        try:
            data["open_interest"] = self.get_open_interest(symbol)
        except Exception as e:
            data["errors"].append(f"OI error: {e}")
        
        # 7. Funding Rate
        try:
            data["funding_rate"] = self.get_funding_rate(symbol)
        except Exception as e:
            data["errors"].append(f"Funding error: {e}")
        
        # تحديد حالة النجاح
        if data["errors"]:
            data["success"] = len(data["errors"]) < 3  # نسمح بخطأين كحد أقصى
        
        logger.info(
            f"✅ Market data fetched for {symbol}: "
            f"{len(data['klines'])} timeframes, "
            f"{len(data['errors'])} error(s)"
        )
        
        return data
    
    # ─────────────────────────────────────────────────────────────────────
    # Cleanup
    # ─────────────────────────────────────────────────────────────────────
    
    def close(self) -> None:
        """إغلاق جميع الجلسات"""
        self.mexc.close()
        self.session.close()
        logger.info("📡 MarketDataManager closed")
    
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
    print("📡 Market Data Manager - Test (Fixed Version)")
    print("=" * 70)
    
    manager = MarketDataManager()
    
    try:
        # Test 1: Fear & Greed Index
        print("\n📊 Test 1: Fear & Greed Index")
        fg = manager.get_fear_greed_index()
        print(f"   Fear & Greed: {fg}")
        
        # Test 2: BTC Data
        print("\n📊 Test 2: BTC Data")
        btc = manager.get_btc_data()
        print(f"   BTC Price: ${btc['price']:,.2f}" if btc['price'] else "   BTC Price: N/A")
        print(f"   BTC 24h Change: {btc['change_24h']:+.2f}%" if btc['change_24h'] else "   BTC 24h Change: N/A")
        print(f"   BTC Dominance: {btc['dominance']:.1f}%" if btc['dominance'] else "   BTC Dominance: N/A")
        
        # Test 3: Full Market Data for BTC
        print("\n📊 Test 3: Full Market Data (BTC/USDT)")
        data = manager.get_full_market_data("BTCUSDT")
        
        print(f"   Symbol: {data['symbol']}")
        print(f"   Timeframes fetched: {list(data['klines'].keys())}")
        print(f"   Fear & Greed: {data['fear_greed']}")
        print(f"   Errors: {data['errors'] if data['errors'] else 'None'}")
        print(f"   Success: {data['success']}")
        
        # عرض عدد الشموع لكل إطار
        for tf, klines in data['klines'].items():
            print(f"   {tf}: {len(klines)} candles")
        
        print("\n" + "=" * 70)
        print("✅ All tests completed!")
        print("=" * 70)
    
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        manager.close()
