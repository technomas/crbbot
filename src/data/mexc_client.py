"""
MEXC Spot Market Microstructure Client.
Fetches strictly closed OHLCV candles and extracts L2 Order Book liquidity walls.
"""

from typing import List, Dict, Any, Optional
import ccxt
import pandas as pd
from pydantic import BaseModel


class OrderBookWallResult(BaseModel):
    """Result of order book liquidity wall analysis."""
    symbol: str
    current_price: float
    wall_price: float
    wall_value_usd: float
    buy_walls_count: int
    has_dominant_wall: bool
    bid_to_ask_ratio: float


class MexcSpotClient:
    """Client for MEXC Spot market data using CCXT."""

    def __init__(self, api_key: str = "", api_secret: str = ""):
        # تهيئة اتصال MEXC للسبوت فقط دون الحاجة لحساب حقيقي في البيانات العامة
        self.exchange = ccxt.mexc({
            "apiKey": api_key,
            "secret": api_secret,
            "enableRateLimit": True,
            "options": {
                "defaultType": "spot",
            }
        })

    def fetch_closed_ohlcv(
        self,
        symbol: str,
        timeframe: str = "15m",
        limit: int = 100
    ) -> pd.DataFrame:
        """
        Fetches OHLCV candles and strictly drops the currently forming (open) candle.
        Ensures zero lookahead bias and validated timestamp order.
        """
        # نطلب شمعة إضافية لأننا سنحذف الشمعة الأخيرة المفتوحة
        raw_candles = self.exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit + 1)
        if not raw_candles:
            return pd.DataFrame()

        df = pd.DataFrame(
            raw_candles,
            columns=["timestamp", "open", "high", "low", "close", "volume"]
        )

        # تحويل الأعمدة إلى أرقام
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        # القاعدة الصارمة: إسقاط الشمعة الأخيرة الحالية (Forming Candle)
        df_closed = df.iloc[:-1].copy()

        # التحقق من ترتيب التواريخ تصاعدياً وعدم وجود تكرار
        df_closed = df_closed.drop_duplicates(subset=["timestamp"]).sort_values("timestamp")
        df_closed.reset_index(drop=True, inplace=True)
        return df_closed

    def fetch_order_book_walls(
        self,
        symbol: str,
        depth: int = 50,
        wall_mult: float = 3.0,
        proximity_pct: float = 2.5
    ) -> OrderBookWallResult:
        """
        Analyzes L2 order book depth to discover buying liquidity walls
        located within proximity_pct below current price.
        """
        ob = self.exchange.fetch_order_book(symbol, limit=depth)
        bids = ob.get("bids", [])
        asks = ob.get("asks", [])

        if not bids or not asks:
            return OrderBookWallResult(
                symbol=symbol,
                current_price=0.0,
                wall_price=0.0,
                wall_value_usd=0.0,
                buy_walls_count=0,
                has_dominant_wall=False,
                bid_to_ask_ratio=1.0
            )

        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])
        current_price = (best_bid + best_ask) / 2.0

        # حساب إجمالي حجم الطلبات مقارنة بالعروض (Bid to Ask Ratio)
        total_bid_usd = sum(float(b[0]) * float(b[1]) for b in bids[:20])
        total_ask_usd = sum(float(a[0]) * float(a[1]) for a in asks[:20])
        ratio = round(total_bid_usd / total_ask_usd, 2) if total_ask_usd > 0 else 1.0

        # احتساب متوسط حجم طلبات الشراء العادية (Baseline Volume)
        bid_volumes = [float(b[1]) for b in bids[:20]]
        avg_volume = sum(bid_volumes) / len(bid_volumes) if bid_volumes else 1.0
        wall_threshold = avg_volume * wall_mult

        # البحث عن جدران الشراء التي تقع ضمن 2.5% أسفل السعر الحالي
        qualifying_walls: List[tuple[float, float, float]] = []  # (price, volume, usd_value)

        for price_level, vol in bids:
            p = float(price_level)
            v = float(vol)
            distance_from_price_pct = ((current_price - p) / current_price) * 100.0

            # يجب أن يكون الجدار قريباً من السعر الحالي (بين 0.05% و 2.5%)
            if 0.05 <= distance_from_price_pct <= proximity_pct:
                if v >= wall_threshold:
                    qualifying_walls.append((p, v, p * v))

        # فرز الجدران لاختيار الجدار الأكبر من حيث القيمة الدولارية
        if qualifying_walls:
            # ترتيب حسب القيمة الدولارية تنازلياً
            qualifying_walls.sort(key=lambda x: x[2], reverse=True)
            primary_wall = qualifying_walls[0]
            wall_price = primary_wall[0]
            wall_value_usd = primary_wall[2]
            buy_walls_count = len(qualifying_walls)
            has_dominant_wall = True
        else:
            wall_price = best_bid
            wall_value_usd = best_bid * bids[0][1]
            buy_walls_count = 0
            has_dominant_wall = False

        return OrderBookWallResult(
            symbol=symbol,
            current_price=round(current_price, 6),
            wall_price=round(wall_price, 6),
            wall_value_usd=round(wall_value_usd, 2),
            buy_walls_count=buy_walls_count,
            has_dominant_wall=has_dominant_wall,
            bid_to_ask_ratio=ratio
        )