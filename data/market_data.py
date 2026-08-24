"""
==============================================================================
Crypto Signal Bot - Market Data Manager
==============================================================================
مدير بيانات السوق - يجمع البيانات من مصادر متعددة ويوحدها

المصادر:
1. MEXC API: OHLCV, Ticker, Order Book (أطر أصلية: 15m, 1h, 4h, 1d, 1W)
2. CoinGecko API: Market Cap, BTC Dominance
3. Alternative.me: Fear & Greed Index
4. Coinalyze: Open Interest, Funding Rate (بديل مجاني لـ CoinGlass)

المسؤوليات:
- تجميع البيانات من جميع المصادر
- التحقق من صحتها
- توحيدها في صيغة واحدة
- التعامل مع فشل المصادر بشكل أنيق

الأطر الزمنية المستخدمة (جميعها أصلية على MEXC - لا تجميع):
- 15m (15 دقيقة)
- 1h (ساعة واحدة)
- 4h (4 ساعات)
- 1d (يومي)
- 1W (أسبوعي) - Macro Trend

آخر تحديث: المرحلة الرابعة (Native Timeframes + LIMIT_PER_TF)
==============================================================================
"""

from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timezone
try:
    import requests
except ImportError:  # Keep the scanner runnable with the Python stdlib alone.
    import json
    import urllib.request
    import urllib.parse

    class _Response:
        def __init__(self, response):
            self.status_code = response.status
            self._body = response.read()
        def json(self):
            return json.loads(self._body.decode("utf-8"))

    class _Session:
        def __init__(self):
            self.headers = {}
        def get(self, url, timeout=15):
            req = urllib.request.Request(url, headers=self.headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    return _Response(response)
            except Exception:
                class Failed:
                    status_code = 599
                    def json(self):
                        return {}
                return Failed()
        def close(self):
            pass

    class requests:
        Session = _Session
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
    
    # الأطر الزمنية المطلوبة (جميعها أصلية على MEXC)
    REQUIRED_TIMEFRAMES = ["15m", "1h", "4h", "1d", "1W"]
    
    # الحد الأدنى لعدد الشموع المطلوب لكل إطار
    # ملاحظة: 1W يحتاج عدداً أقل (100 أسبوع = سنتين تقريباً)
    MIN_CANDLES_PER_TF = {
        "15m": 200,
        "1h": 200,
        "4h": 200,
        "1d": 200,
        "1W": 100,    # 100 أسبوع ≈ سنتين
    }
    
    # الحد الأقصى لعدد الشموع المطلوب من MEXC لكل إطار
    # ملاحظة: لا نطلب 500 شمعة لـ 1W لأن:
    # - 500 أسبوع = 9.6 سنة
    # - العملات الجديدة قد لا تتوفر لها هذه البيانات
    # - قد يسبب مشاكل في الـ validator
    LIMIT_PER_TF = {
        "15m": 500,   # ≈ 5 أيام
        "1h": 500,    # ≈ 20 يوم
        "4h": 500,    # ≈ 83 يوم
        "1d": 500,    # ≈ 1.4 سنة
        "1W": 150,    # ≈ 2.9 سنة (كافي لـ EMA200 الأسبوعي)
    }
    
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
        جلب Klines لجميع الأطر الزمنية (أطر أصلية على MEXC)
        
        Args:
            symbol: رمز العملة (مثل "BTCUSDT")
            limit: الحد الأقصى الافتراضي لعدد الشموع (سيتم تعديله تلقائياً لـ 1W)
        
        Returns:
            {
                "15m": [[timestamp, open, high, low, close, volume], ...],
                "1h": [...],
                "4h": [...],
                "1d": [...],
                "1W": [...],
            }
        
        Note:
            - جميع الأطر أصلية على MEXC (لا تجميع)
            - 1W يستخدم limit مخصص (150 شمعة) لتجنب مشاكل البيانات التاريخية
        """
        all_klines = {}
        
        for tf in self.REQUIRED_TIMEFRAMES:
            try:
                # تحديد limit المخصص لكل إطار
                tf_limit = self.LIMIT_PER_TF.get(tf, limit)
                
                # جلب Klines من MEXC (إطار أصلي، بدون تجميع)
                klines = self.mexc.get_klines(symbol, tf, limit=tf_limit)
                
                # التحقق من الصحة مع حد أدنى مخصص لكل إطار
                is_valid, errors = self.validator.validate_klines(
                    klines,
                    symbol=symbol,
                    timeframe=tf,
                    min_candles=self.MIN_CANDLES_PER_TF.get(tf, 200),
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
        
        # إرجاع النتيجة بعد انتهاء الـ loop
        successful_tfs = sum(1 for v in all_klines.values() if v)
        total_candles = sum(len(v) for v in all_klines.values())
        
        logger.info(
            f"📊 Fetched klines for {symbol}: "
            f"{total_candles} total candles across "
            f"{successful_tfs}/{len(self.REQUIRED_TIMEFRAMES)} timeframes"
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
        """جلب الـ Spread (نسبة مئوية)"""
        return self.mexc.get_spread(symbol)
    
    # ─────────────────────────────────────────────────────────────────────
    # BTC Data (Filter)
    # ─────────────────────────────────────────────────────────────────────
    
    def get_btc_data(self) -> Dict[str, Any]:
        """
        جلب بيانات BTC اللازمة للـ BTC Filter
        
        Returns:
            {
                "price": float,               # السعر الحالي
                "change_24h": float,          # التغيير خلال 24h (%)
                "change_4h": float,           # التغيير خلال 4H الأخيرة (%)
                "klines": {
                    "4h": [...],              # شموع 4H
                    "1d": [...],              # شموع يومية
                    "1W": [...],              # شموع أسبوعية (للتحليل الأعمق)
                },
                "dominance": float,           # BTC Dominance (%)
                "dominance_change": float,    # التغيير في Dominance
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
            
            # Klines 4H لحساب change_4h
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
            
            # Klines 1W (للتحليل الأسبوعي)
            # نطلب عدداً أقل لأن BTC موجود منذ سنوات طويلة
            klines_1w = self.mexc.get_klines("BTCUSDT", "1W", limit=150)
            btc_data["klines"]["1W"] = klines_1w
        
        except Exception as e:
            logger.error(f"❌ Failed to fetch BTC data: {e}")
        
        # BTC Dominance من CoinGecko
        dominance_data = self._get_btc_dominance()
        if dominance_data:
            btc_data["dominance"] = dominance_data.get("dominance")
            btc_data["dominance_change"] = dominance_data.get("change_24h")
        
        return btc_data
    
    def _get_btc_dominance(self) -> Optional[Dict[str, float]]:
        """
        جلب BTC Dominance من CoinGecko
        
        Returns:
            {
                "dominance": float,       # النسبة المئوية
                "change_24h": None,       # غير متوفر في CoinGecko
            }
        """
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
                    
                    # تخزين في الـ cache (5 دقائق)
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
            قيمة المؤشر (0-100) أو None في حالة الفشل
        
        Note:
            0-24: Extreme Fear (خوف شديد)
            25-49: Fear (خوف)
            50-74: Greed (جشع)
            75-100: Extreme Greed (جشع شديد)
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
                    
                    # تخزين في الـ cache (ساعة واحدة)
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
    
    def get_derivatives_data(self, symbol: str) -> Dict[str, Optional[float]]:
        """Fetch current OI, real 24h OI change, and funding rate.

        Missing derivatives data is represented by None; it is never converted
        into a positive score by the scoring layer.
        """
        cache_key = f"derivatives:{symbol}"
        cached = self.cache.get(cache_key)
        if isinstance(cached, dict):
            return cached

        result: Dict[str, Optional[float]] = {
            "open_interest": None,
            "open_interest_change_24h": None,
            "funding_rate": None,
            "liquidations_24h": None,
        }

        try:
            url = f"{self.COINALYZE_BASE_URL}/open-interest/history"
            response = self.session.get(
                url,
                params={"symbol": symbol, "interval": "1h", "limit": 25},
                timeout=15,
            )
            if response.status_code == 200:
                rows = response.json() or []
                values = []
                for row in rows:
                    value = row.get("oi", row.get("openInterest", row.get("value")))
                    if value is not None:
                        try:
                            values.append(float(value))
                        except (TypeError, ValueError):
                            continue
                if values:
                    result["open_interest"] = values[-1]
                    if len(values) >= 2 and values[0] > 0:
                        result["open_interest_change_24h"] = (values[-1] - values[0]) / values[0] * 100.0
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch OI for {symbol}: {e}")

        try:
            url = f"{self.COINALYZE_BASE_URL}/funding-rate/history"
            response = self.session.get(
                url,
                params={"symbol": symbol, "limit": 1},
                timeout=15,
            )
            if response.status_code == 200:
                rows = response.json() or []
                if rows:
                    value = rows[-1].get("fundingRate", rows[-1].get("funding_rate"))
                    if value is not None:
                        result["funding_rate"] = float(value)
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch funding for {symbol}: {e}")

        # Short cache: derivatives change frequently.
        self.cache.set(cache_key, result, ttl=300.0)
        return result

    def get_open_interest(self, symbol: str) -> Optional[float]:
        """Backward-compatible wrapper returning current OI only."""
        return self.get_derivatives_data(symbol).get("open_interest")
    
    def get_funding_rate(self, symbol: str) -> Optional[float]:
        """
        جلب Funding Rate من Coinalyze
        
        Args:
            symbol: رمز العملة
        
        Returns:
            Funding Rate (قيمة عشرية مثل 0.0001 = 0.01%) أو None
        
        Note:
            - Funding Rate سلبي = Shorts تدفع للـ Longs (إيجابي للإشارة)
            - Funding Rate إيجابي مرتفع = تحذير من قمة محتملة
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
                    
                    # تخزين في الـ cache (5 دقائق)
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
            dict شامل بجميع البيانات:
            {
                "symbol": str,
                "timestamp": str (ISO format),
                "klines": {
                    "15m": [...],
                    "1h": [...],
                    "4h": [...],
                    "1d": [...],
                    "1W": [...],
                },
                "ticker": {...},
                "spread": float,
                "btc": {
                    "price": float,
                    "change_24h": float,
                    "change_4h": float,
                    "klines": {...},
                    "dominance": float,
                    "dominance_change": float,
                },
                "fear_greed": int,
                "open_interest": float,
                "funding_rate": float,
                "success": bool,
                "errors": List[str],
            }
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
            "open_interest_change_24h": None,
            "funding_rate": None,
            "liquidations_24h": None,
            
            # حالة النجاح
            "success": True,
            "errors": [],
        }
        
        # 1. Klines لجميع الأطر الزمنية (أهم مصدر)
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
        
        # 4. BTC Data (Filter)
        try:
            data["btc"] = self.get_btc_data()
        except Exception as e:
            data["errors"].append(f"BTC data error: {e}")
        
        # 5. Fear & Greed
        try:
            data["fear_greed"] = self.get_fear_greed_index()
        except Exception as e:
            data["errors"].append(f"Fear & Greed error: {e}")
        
        # 6. Derivatives (optional enrichment; missing data is NOT an error)
        try:
            derivatives = self.get_derivatives_data(symbol)
            data.update(derivatives)
        except Exception as e:
            logger.warning(f"⚠️ Derivatives unavailable for {symbol}: {e}")
        
        # Core success depends only on market data required for technical analysis.
        # Optional sources (OI/Funding/F&G/BTC.D) must not make a symbol look
        # successful nor should their absence create positive score points.
        successful_core_tfs = sum(1 for v in data["klines"].values() if v)
        if successful_core_tfs < 3:
            data["success"] = False
            data["errors"].append(
                f"CRITICAL: only {successful_core_tfs}/{len(self.REQUIRED_TIMEFRAMES)} core timeframes available"
            )
        
        logger.info(
            f"✅ Market data fetched for {symbol}: "
            f"{len(data['klines'])} timeframes, "
            f"{len(data['errors'])} error(s), "
            f"success={data['success']}"
        )
        
        return data
    
    # ─────────────────────────────────────────────────────────────────────
    # Utility Methods
    # ─────────────────────────────────────────────────────────────────────
    
    def get_all_symbols(self) -> List[str]:
        """
        جلب جميع العملات المتاحة من MEXC (أزواج USDT النشطة)
        
        Returns:
            قائمة بالرموز مثل ["BTCUSDT", "ETHUSDT", ...]
        """
        return self.mexc.get_all_symbols()
    
    def filter_symbols_by_volume(
        self,
        symbols: List[str],
        min_volume_usd: float = 2_000_000,
    ) -> List[str]:
        """
        تصفية العملات حسب حجم التداول خلال 24h
        
        Args:
            symbols: قائمة الرموز
            min_volume_usd: الحد الأدنى لحجم التداول بالـ USDT
        
        Returns:
            قائمة العملات المفلترة
        """
        filtered = []
        
        for symbol in symbols:
            try:
                ticker = self.mexc.get_ticker_24h(symbol, use_cache=True)
                if isinstance(ticker, dict):
                    quote_volume = float(ticker.get("quoteVolume", 0))
                    if quote_volume >= min_volume_usd:
                        filtered.append(symbol)
            except Exception as e:
                logger.debug(f"Failed to check volume for {symbol}: {e}")
                continue
        
        logger.info(
            f"🔍 Filtered {len(filtered)}/{len(symbols)} symbols "
            f"by volume >= ${min_volume_usd:,.0f}"
        )
        
        return filtered
    
    # ─────────────────────────────────────────────────────────────────────
    # Cleanup
    # ─────────────────────────────────────────────────────────────────────
    
    def close(self) -> None:
        """إغلاق جميع الجلسات (MEXC + external HTTP session)"""
        self.mexc.close()
        self.session.close()
        logger.info("📡 MarketDataManager closed")
    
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
    print("📡 Market Data Manager - Test (Native Timeframes)")
    print("=" * 70)
    
    manager = MarketDataManager()
    
    try:
        # Test 1: Fear & Greed Index
        print("\n📊 Test 1: Fear & Greed Index")
        fg = manager.get_fear_greed_index()
        if fg is not None:
            sentiment = ""
            if fg < 25:
                sentiment = "😨 Extreme Fear"
            elif fg < 50:
                sentiment = "😟 Fear"
            elif fg < 75:
                sentiment = "🙂 Greed"
            else:
                sentiment = "🤑 Extreme Greed"
            print(f"   Fear & Greed: {fg} ({sentiment})")
        else:
            print("   Fear & Greed: N/A")
        
        # Test 2: BTC Data
        print("\n📊 Test 2: BTC Data")
        btc = manager.get_btc_data()
        print(f"   BTC Price: ${btc['price']:,.2f}" if btc['price'] else "   BTC Price: N/A")
        print(f"   BTC 24h Change: {btc['change_24h']:+.2f}%" if btc['change_24h'] else "   BTC 24h Change: N/A")
        print(f"   BTC 4h Change: {btc['change_4h']:+.2f}%" if btc['change_4h'] else "   BTC 4h Change: N/A")
        print(f"   BTC Dominance: {btc['dominance']:.1f}%" if btc['dominance'] else "   BTC Dominance: N/A")
        
        # عرض عدد شموع BTC
        if btc['klines']:
            for tf, klines in btc['klines'].items():
                if klines:
                    print(f"   BTC {tf}: {len(klines)} candles")
        
        # Test 3: Full Market Data for BTC
        print("\n📊 Test 3: Full Market Data (BTC/USDT)")
        data = manager.get_full_market_data("BTCUSDT")
        
        print(f"   Symbol: {data['symbol']}")
        print(f"   Timestamp: {data['timestamp']}")
        print(f"   Timeframes fetched: {list(data['klines'].keys())}")
        print(f"   Fear & Greed: {data['fear_greed']}")
        print(f"   Spread: {data['spread']:.4f}%" if data['spread'] else "   Spread: N/A")
        print(f"   Open Interest: {data['open_interest']}" if data['open_interest'] else "   Open Interest: N/A")
        print(f"   Funding Rate: {data['funding_rate']}" if data['funding_rate'] else "   Funding Rate: N/A")
        print(f"   Errors: {data['errors'] if data['errors'] else 'None'}")
        print(f"   Success: {data['success']}")
        
        # عرض عدد الشموع لكل إطار
        print("\n   Klines per timeframe:")
        for tf, klines in data['klines'].items():
            status = "✅" if klines else "❌"
            print(f"   {status} {tf}: {len(klines)} candles")
        
        # Test 4: Alternative Coin (ETH)
        print("\n📊 Test 4: Full Market Data (ETH/USDT)")
        eth_data = manager.get_full_market_data("ETHUSDT")
        print(f"   Symbol: {eth_data['symbol']}")
        print(f"   Timeframes: {list(eth_data['klines'].keys())}")
        print(f"   Success: {eth_data['success']}")
        for tf, klines in eth_data['klines'].items():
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
