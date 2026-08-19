"""
==============================================================================
Crypto Signal Bot - Symbol Scanner
==============================================================================
مسح العملات عالية السيولة من MEXC

المنطق:
1. جلب جميع أزواج USDT
2. استبعاد Stablecoins والعملات المحظورة
3. تصفية حسب حجم التداول
4. ترتيب حسب الحجم (الأعلى أولاً)
5. دمج مع قائمة الأولوية
==============================================================================
"""

import logging
from typing import List, Set

from data.market_data import MarketDataManager

try:
    from config.settings import DEFAULT_COIN_FILTER
except ImportError:
    DEFAULT_COIN_FILTER = None

logger = logging.getLogger(__name__)


# Stablecoins شائعة (يتم استبعادها)
STABLECOINS = {
    "USDC", "BUSD", "TUSD", "DAI", "FDUSD", "USDP", "EUR", "EUR",
    "USD", "USDE", "PYUSD", "GUSD", "FRAX",
}


class SymbolScanner:
    """
    ماسح العملات
    
    الاستخدام:
        scanner = SymbolScanner(market_data_manager)
        symbols = scanner.get_top_symbols(limit=20)
    """
    
    def __init__(
        self,
        market_data: MarketDataManager,
        min_volume_usd: float = 2_000_000,
    ):
        self.market_data = market_data
        self.min_volume = min_volume_usd
        
        self.coin_filter = DEFAULT_COIN_FILTER
    
    def _is_stablecoin(self, symbol: str) -> bool:
        """فحص إذا كانت العملة stablecoin"""
        base = symbol.replace("USDT", "")
        return base in STABLECOINS
    
    def _is_excluded(self, symbol: str) -> bool:
        """فحص إذا كانت العملة في قائمة الاستبعاد"""
        if not self.coin_filter:
            return False
        
        formatted = symbol.replace("USDT", "/USDT")
        return formatted in self.coin_filter.excluded_symbols
    
    def get_top_symbols(self, limit: int = 20) -> List[str]:
        """
        جلب أفضل العملات حسب السيولة
        
        Args:
            limit: عدد العملات المطلوب
        
        Returns:
            قائمة الرموز مثل ["BTCUSDT", "ETHUSDT", ...]
        """
        try:
            # جلب جميع الـ tickers (استدعاء واحد)
            tickers = self.market_data.mexc.get_ticker_24h(use_cache=True)
            
            if not isinstance(tickers, list):
                logger.error("❌ Unexpected ticker format")
                return self._get_priority_symbols(limit)
            
            # تصفية وترتيب
            candidates = []
            
            for t in tickers:
                symbol = t.get("symbol", "")
                
                # أزواج USDT فقط
                if not symbol.endswith("USDT"):
                    continue
                
                # استبعاد stablecoins
                if self._is_stablecoin(symbol):
                    continue

                # استبعاد الرموز ذات الصيغ الغريبة (أقواس، رموز خاصة)
                if "(" in symbol or ")" in symbol:
                    continue
                    
                # استبعاد المحظورة
                if self._is_excluded(symbol):
                    continue
                
                # تصفية حسب الحجم
                try:
                    quote_volume = float(t.get("quoteVolume", 0))
                except (ValueError, TypeError):
                    continue
                
                if quote_volume < self.min_volume:
                    continue
                
                candidates.append((symbol, quote_volume))
            
            # ترتيب حسب الحجم تنازلياً
            candidates.sort(key=lambda x: x[1], reverse=True)
            
            top = [s for s, v in candidates[:limit]]
            
            logger.info(f"🔍 Scanned {len(candidates)} candidates, selected top {len(top)}")
            return top
        
        except Exception as e:
            logger.error(f"❌ Scanner failed: {e}")
            return self._get_priority_symbols(limit)
    
    def _get_priority_symbols(self, limit: int) -> List[str]:
        """قائمة احتياطية من العملات الرئيسية"""
        priority = [
            "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT",
            "ADAUSDT", "DOGEUSDT", "AVAXUSDT", "DOTUSDT", "LINKUSDT",
            "MATICUSDT", "LTCUSDT", "ATOMUSDT", "UNIUSDT", "ETCUSDT",
        ]
        return priority[:limit]


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("🔍 Symbol Scanner - Test")
    print("=" * 70)
    
    manager = MarketDataManager()
    scanner = SymbolScanner(manager)
    
    try:
        symbols = scanner.get_top_symbols(limit=15)
        
        print(f"\n📊 Top {len(symbols)} symbols by liquidity:")
        for i, s in enumerate(symbols, 1):
            print(f"   {i:>2}. {s}")
        
        print("\n" + "=" * 70)
    finally:
        manager.close()
