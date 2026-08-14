"""
==============================================================================
Crypto Signal Bot - Data Validator
==============================================================================
نظام التحقق من صحة البيانات قبل استخدامها في التحليل

الفحوصات:
1. فحص القيم الشاذة (NaN, Infinity, Negative)
2. فحص التسلسل الزمني (Timestamps)
3. فحص كفاية البيانات
4. فحص العلاقة بين OHLC
5. فحص الحجم
==============================================================================
"""

import math
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime, timezone
import logging

logger = logging.getLogger(__name__)


class DataValidationError(Exception):
    """خطأ في التحقق من صحة البيانات"""
    pass


class DataValidator:
    """
    مدقق صحة البيانات
    
    الاستخدام:
        validator = DataValidator()
        
        # فحص klines
        is_valid, errors = validator.validate_klines(klines_data)
        
        # فحص ticker
        is_valid, errors = validator.validate_ticker(ticker_data)
    """
    
    def __init__(self, min_candles: int = 200, max_price_change_percent: float = 50.0):
        """
        تهيئة المدقق
        
        Args:
            min_candles: الحد الأدنى لعدد الشموع المطلوبة
            max_price_change_percent: أقصى تغيير سعري مقبول بين شمعتين متتاليتين
        """
        self.min_candles = min_candles
        self.max_price_change_percent = max_price_change_percent
    
    def validate_klines(
        self,
        klines: List[List],
        symbol: str = "UNKNOWN",
        timeframe: str = "1h",
        min_candles: Optional[int] = None,
    ) -> Tuple[bool, List[str]]:
        """
        التحقق من صحة بيانات Klines (OHLCV)
        
        Args:
            klines: قائمة الشموع [[timestamp, open, high, low, close, volume], ...]
            symbol: رمز العملة
            timeframe: الإطار الزمني
        
        Returns:
            (is_valid, errors)
        """
        errors = []
        
        # ── فحص 1: كفاية البيانات ──
        required = min_candles if min_candles is not None else self.min_candles
        if len(klines) < required:
            errors.append(
                f"Insufficient data: {len(klines)} candles < {required} required"
            )
        
        if len(klines) == 0:
            errors.append("Empty klines data")
            return False, errors
        
        # ── فحص 2: القيم الشاذة ──
        for i, candle in enumerate(klines):
            if len(candle) < 6:
                errors.append(f"Candle {i}: incomplete data (len={len(candle)})")
                continue
            
            timestamp, open_p, high, low, close, volume = candle[:6]
            
            # فحص NaN و Infinity
            values = [open_p, high, low, close, volume]
            for j, val in enumerate(values):
                if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
                    errors.append(f"Candle {i}: invalid value at position {j}")
            
            # فحص القيم السالبة
            if open_p < 0 or high < 0 or low < 0 or close < 0:
                errors.append(f"Candle {i}: negative price detected")
            
            if volume < 0:
                errors.append(f"Candle {i}: negative volume detected")
            
            # فحص العلاقة OHLC
            if high < low:
                errors.append(f"Candle {i}: high ({high}) < low ({low})")
            
            if high < open_p or high < close:
                errors.append(f"Candle {i}: high ({high}) < open/close")
            
            if low > open_p or low > close:
                errors.append(f"Candle {i}: low ({low}) > open/close")
        
        # ── فحص 3: التسلسل الزمني ──
        timestamps = [c[0] for c in klines if len(c) > 0]
        for i in range(1, len(timestamps)):
            if timestamps[i] <= timestamps[i - 1]:
                errors.append(f"Timestamp order violation at index {i}")
                break
        
        # ── فحص 4: التغيرات السعرية الشاذة ──
        closes = [c[4] for c in klines if len(c) >= 5]
        for i in range(1, len(closes)):
            if closes[i - 1] > 0:
                change_percent = abs((closes[i] - closes[i - 1]) / closes[i - 1]) * 100
                if change_percent > self.max_price_change_percent:
                    errors.append(
                        f"Abnormal price change at index {i}: {change_percent:.1f}% "
                        f"(max allowed: {self.max_price_change_percent}%)"
                    )
                    break
        
        # ── فحص 5: الحجم ──
        volumes = [c[5] for c in klines if len(c) >= 6]
        if volumes:
            zero_volume_count = sum(1 for v in volumes if v == 0)
            zero_volume_ratio = zero_volume_count / len(volumes)
            
            if zero_volume_ratio > 0.5:
                errors.append(
                    f"Too many zero-volume candles: {zero_volume_ratio:.1%}"
                )
        
        is_valid = len(errors) == 0
        
        if not is_valid:
            logger.warning(
                f"⚠️ Data validation failed for {symbol} ({timeframe}): "
                f"{len(errors)} error(s)"
            )
            for error in errors[:5]:  # أول 5 أخطاء فقط
                logger.warning(f"   - {error}")
        
        return is_valid, errors
    
    def validate_ticker(
        self,
        ticker: Dict[str, Any],
        symbol: str = "UNKNOWN",
    ) -> Tuple[bool, List[str]]:
        """
        التحقق من صحة بيانات Ticker 24h
        
        Args:
            ticker: بيانات الـ ticker
            symbol: رمز العملة
        
        Returns:
            (is_valid, errors)
        """
        errors = []
        
        required_fields = [
            "symbol", "lastPrice", "highPrice", "lowPrice",
            "volume", "quoteVolume", "openPrice",
        ]
        
        for field in required_fields:
            if field not in ticker:
                errors.append(f"Missing field: {field}")
            elif ticker[field] is None:
                errors.append(f"Null field: {field}")
        
        # فحص القيم
        if "lastPrice" in ticker and ticker["lastPrice"]:
            try:
                price = float(ticker["lastPrice"])
                if price <= 0:
                    errors.append(f"Invalid lastPrice: {price}")
            except (ValueError, TypeError):
                errors.append(f"Invalid lastPrice format: {ticker['lastPrice']}")
        
        if "highPrice" in ticker and "lowPrice" in ticker:
            try:
                high = float(ticker["highPrice"])
                low = float(ticker["lowPrice"])
                if high < low:
                    errors.append(f"highPrice ({high}) < lowPrice ({low})")
            except (ValueError, TypeError):
                pass
        
        is_valid = len(errors) == 0
        
        if not is_valid:
            logger.warning(f"⚠️ Ticker validation failed for {symbol}: {errors}")
        
        return is_valid, errors
    
    def validate_order_book(
        self,
        order_book: Dict[str, Any],
        symbol: str = "UNKNOWN",
    ) -> Tuple[bool, List[str]]:
        """
        التحقق من صحة بيانات Order Book
        
        Args:
            order_book: بيانات الـ order book
            symbol: رمز العملة
        
        Returns:
            (is_valid, errors)
        """
        errors = []
        
        if "bids" not in order_book:
            errors.append("Missing bids")
        
        if "asks" not in order_book:
            errors.append("Missing asks")
        
        if "bids" in order_book and "asks" in order_book:
            bids = order_book["bids"]
            asks = order_book["asks"]
            
            if not bids:
                errors.append("Empty bids")
            
            if not asks:
                errors.append("Empty asks")
            
            if bids and asks:
                best_bid = float(bids[0][0])
                best_ask = float(asks[0][0])
                
                if best_bid >= best_ask:
                    errors.append(
                        f"Invalid spread: bid ({best_bid}) >= ask ({best_ask})"
                    )
        
        is_valid = len(errors) == 0
        return is_valid, errors
    
    def validate_timeframe_data(
        self,
        data: Dict[str, List],
        required_timeframes: List[str],
    ) -> Tuple[bool, List[str]]:
        """
        التحقق من توفر بيانات جميع الأطر الزمنية
        
        Args:
            data: بيانات الأطر الزمنية {"15m": [...], "1h": [...], ...}
            required_timeframes: الأطر المطلوبة
        
        Returns:
            (is_valid, errors)
        """
        errors = []
        
        for tf in required_timeframes:
            if tf not in data:
                errors.append(f"Missing timeframe: {tf}")
            elif not data[tf]:
                errors.append(f"Empty data for timeframe: {tf}")
            elif len(data[tf]) < self.min_candles:
                errors.append(
                    f"Insufficient data for {tf}: {len(data[tf])} < {self.min_candles}"
                )
        
        is_valid = len(errors) == 0
        return is_valid, errors


# إنشاء مدقق افتراضي
DEFAULT_VALIDATOR = DataValidator(min_candles=200, max_price_change_percent=50.0)
