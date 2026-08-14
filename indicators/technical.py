"""
==============================================================================
Crypto Signal Bot - Technical Indicators
==============================================================================
حساب المؤشرات الفنية باستخدام pandas_ta

المؤشرات المحسوبة:
- EMA (50, 200): لتحديد الاتجاه
- RSI (14): لقياس الزخم
- ATR (14): لقياس التقلب
- MACD (12, 26, 9): لتأكيد الاتجاه
- OBV: لتأكيد الحجم
- Stochastic RSI: للزخم الدقيق
- Volume MA: متوسط الحجم

الاستخدام:
    ti = TechnicalIndicators()
    result = ti.calculate_all(klines_1h)
    # => {"rsi": 55.2, "ema_50": 65000, "ema_200": 64500, ...}
==============================================================================
"""

import pandas as pd
import numpy as np
import pandas_ta as ta
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)


class TechnicalIndicators:
    """
    حاسبة المؤشرات الفنية
    
    تحول بيانات OHLCV الخام إلى مؤشرات فنية جاهزة للتحليل.
    
    الاستخدام:
        ti = TechnicalIndicators()
        df = ti.klines_to_dataframe(klines)
        result = ti.calculate_all(df)
    """
    
    def __init__(
        self,
        ema_fast: int = 50,
        ema_slow: int = 200,
        rsi_period: int = 14,
        atr_period: int = 14,
        macd_fast: int = 12,
        macd_slow: int = 26,
        macd_signal: int = 9,
        stoch_period: int = 14,
        stoch_k: int = 3,
        stoch_d: int = 3,
        volume_ma_period: int = 20,
    ):
        """
        تهيئة حاسبة المؤشرات
        
        Args:
            ema_fast: فترة EMA السريعة (افتراضي 50)
            ema_slow: فترة EMA البطيئة (افتراضي 200)
            rsi_period: فترة RSI (افتراضي 14)
            atr_period: فترة ATR (افتراضي 14)
            macd_fast: فترة MACD السريعة (افتراضي 12)
            macd_slow: فترة MACD البطيئة (افتراضي 26)
            macd_signal: فترة MACD Signal (افتراضي 9)
            stoch_period: فترة Stochastic (افتراضي 14)
            stoch_k: فترة Stochastic %K (افتراضي 3)
            stoch_d: فترة Stochastic %D (افتراضي 3)
            volume_ma_period: فترة متوسط الحجم (افتراضي 20)
        """
        self.ema_fast = ema_fast
        self.ema_slow = ema_slow
        self.rsi_period = rsi_period
        self.atr_period = atr_period
        self.macd_fast = macd_fast
        self.macd_slow = macd_slow
        self.macd_signal = macd_signal
        self.stoch_period = stoch_period
        self.stoch_k = stoch_k
        self.stoch_d = stoch_d
        self.volume_ma_period = volume_ma_period
    
    @staticmethod
    def klines_to_dataframe(klines: List[List]) -> pd.DataFrame:
        """
        تحويل بيانات Klines إلى pandas DataFrame
        
        Args:
            klines: قائمة الشموع [[timestamp, open, high, low, close, volume], ...]
        
        Returns:
            DataFrame بأعمدة: timestamp, open, high, low, close, volume
        """
        if not klines:
            return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
        
        df = pd.DataFrame(
            klines,
            columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        
        # تحويل الأعمدة إلى float
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        
        # تحويل timestamp إلى datetime
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        
        # تعيين timestamp كـ index
        df.set_index("timestamp", inplace=True)
        
        # إزالة القيم NaN
        df.dropna(inplace=True)
        
        return df
    
    def calculate_all(self, df: pd.DataFrame) -> Dict[str, Any]:
        """
        حساب جميع المؤشرات
        
        Args:
            df: DataFrame يحتوي على OHLCV
        
        Returns:
            dict يحتوي على آخر قيمة لكل مؤشر
        """
        if df.empty or len(df) < max(self.ema_slow, self.rsi_period, self.atr_period) + 10:
            logger.warning("⚠️ Insufficient data for indicators calculation")
            return {}
        
        result = {}
        
        try:
            # ── 1. EMA (50 و 200) ──
            df.ta.ema(length=self.ema_fast, append=True)
            df.ta.ema(length=self.ema_slow, append=True)
            
            ema_fast_col = f"EMA_{self.ema_fast}"
            ema_slow_col = f"EMA_{self.ema_slow}"
            
            if ema_fast_col in df.columns:
                result["ema_fast"] = float(df[ema_fast_col].iloc[-1])
            if ema_slow_col in df.columns:
                result["ema_slow"] = float(df[ema_slow_col].iloc[-1])
            
            # ── 2. RSI (14) ──
            df.ta.rsi(length=self.rsi_period, append=True)
            rsi_col = f"RSI_{self.rsi_period}"
            
            if rsi_col in df.columns:
                result["rsi"] = float(df[rsi_col].iloc[-1])
                
                # آخر 3 قيم من RSI (لاكتشاف التعافي)
                result["rsi_last_3"] = [
                    float(v) for v in df[rsi_col].tail(3).values
                    if not pd.isna(v)
                ]
            
            # ── 3. ATR (14) ──
            df.ta.atr(length=self.atr_period, append=True)
            atr_col = f"ATR_{self.atr_period}"
            
            if atr_col in df.columns:
                result["atr"] = float(df[atr_col].iloc[-1])
            
            # ── 4. MACD ──
            macd = df.ta.macd(
                fast=self.macd_fast,
                slow=self.macd_slow,
                signal=self.macd_signal,
            )
            
            if macd is not None and not macd.empty:
                df = pd.concat([df, macd], axis=1)
                
                # أسماء الأعمدة تختلف حسب pandas_ta
                macd_col = f"MACD_{self.macd_fast}_{self.macd_slow}_{self.macd_signal}"
                signal_col = f"MACDs_{self.macd_fast}_{self.macd_slow}_{self.macd_signal}"
                
                if macd_col in df.columns:
                    result["macd"] = float(df[macd_col].iloc[-1])
                if signal_col in df.columns:
                    result["macd_signal"] = float(df[signal_col].iloc[-1])
            
            # ── 5. OBV (On-Balance Volume) ──
            df.ta.obv(append=True)
            if "OBV" in df.columns:
                result["obv"] = float(df["OBV"].iloc[-1])
                result["obv_change"] = float(
                    df["OBV"].iloc[-1] - df["OBV"].iloc[-2]
                ) if len(df) >= 2 else 0.0
            
            # ── 6. Stochastic RSI ──
            stoch = df.ta.stochrsi(
                length=self.stoch_period,
                k=self.stoch_k,
                d=self.stoch_d,
            )
            
            if stoch is not None and not stoch.empty:
                df = pd.concat([df, stoch], axis=1)
                
                stoch_k_col = f"STOCHRSIk_{self.stoch_period}_{self.stoch_k}_{self.stoch_d}"
                stoch_d_col = f"STOCHRSId_{self.stoch_period}_{self.stoch_k}_{self.stoch_d}"
                
                if stoch_k_col in df.columns:
                    result["stoch_rsi_k"] = float(df[stoch_k_col].iloc[-1])
                if stoch_d_col in df.columns:
                    result["stoch_rsi_d"] = float(df[stoch_d_col].iloc[-1])
            
            # ── 7. Volume MA ──
            df["volume_ma"] = df["volume"].rolling(window=self.volume_ma_period).mean()
            
            if "volume_ma" in df.columns:
                result["volume_ma"] = float(df["volume_ma"].iloc[-1])
                result["current_volume"] = float(df["volume"].iloc[-1])
                
                # RVOL (Relative Volume)
                if result["volume_ma"] > 0:
                    result["rvol"] = result["current_volume"] / result["volume_ma"]
            
            # ── 8. معلومات إضافية ──
            result["current_price"] = float(df["close"].iloc[-1])
            result["data_points"] = len(df)
            
        except Exception as e:
            logger.error(f"❌ Error calculating indicators: {e}")
            import traceback
            traceback.print_exc()
        
        return result
    
    def calculate_for_all_timeframes(
        self,
        klines_dict: Dict[str, List[List]],
    ) -> Dict[str, Dict[str, Any]]:
        """
        حساب المؤشرات لجميع الأطر الزمنية
        
        Args:
            klines_dict: {"15m": [...], "1h": [...], "4h": [...], ...}
        
        Returns:
            {
                "15m": {"rsi": ..., "ema_fast": ..., ...},
                "1h": {...},
                ...
            }
        """
        results = {}
        
        for tf, klines in klines_dict.items():
            if not klines:
                results[tf] = {}
                continue
            
            try:
                df = self.klines_to_dataframe(klines)
                
                if len(df) < 50:
                    logger.warning(f"⚠️ Insufficient data for {tf}: {len(df)} candles")
                    results[tf] = {}
                    continue
                
                result = self.calculate_all(df)
                results[tf] = result
                
                logger.debug(
                    f"✅ Indicators calculated for {tf}: "
                    f"RSI={result.get('rsi', 'N/A')}, "
                    f"EMA50={result.get('ema_fast', 'N/A')}"
                )
            
            except Exception as e:
                logger.error(f"❌ Failed to calculate indicators for {tf}: {e}")
                results[tf] = {}
        
        return results


def calculate_all_indicators(klines: List[List]) -> Dict[str, Any]:
    """
    دالة مساعدة لحساب المؤشرات من Klines مباشرة
    
    Args:
        klines: قائمة الشموع
    
    Returns:
        dict بالمؤشرات
    """
    ti = TechnicalIndicators()
    df = ti.klines_to_dataframe(klines)
    return ti.calculate_all(df)


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("🔬 Technical Indicators - Test")
    print("=" * 70)
    
    # بيانات وهمية (250 شمعة)
    import random
    random.seed(42)
    
    klines = []
    base_price = 60000.0
    for i in range(250):
        price = base_price + random.uniform(-500, 600)
        klines.append([
            i * 3600000,                    # timestamp
            price,                          # open
            price + random.uniform(0, 200), # high
            price - random.uniform(0, 200), # low
            price + random.uniform(-100, 100), # close
            random.uniform(1000, 5000),     # volume
        ])
    
    ti = TechnicalIndicators()
    df = ti.klines_to_dataframe(klines)
    result = ti.calculate_all(df)
    
    print("\n📊 Indicators Results:")
    print(f"   Data Points: {result.get('data_points')}")
    print(f"   Current Price: ${result.get('current_price', 0):,.2f}")
    print(f"\n📈 Trend:")
    print(f"   EMA Fast (50): ${result.get('ema_fast', 0):,.2f}")
    print(f"   EMA Slow (200): ${result.get('ema_slow', 0):,.2f}")
    
    print(f"\n⚡ Momentum:")
    print(f"   RSI: {result.get('rsi', 0):.2f}")
    print(f"   MACD: {result.get('macd', 0):.2f}")
    print(f"   MACD Signal: {result.get('macd_signal', 0):.2f}")
    print(f"   Stoch RSI K: {result.get('stoch_rsi_k', 0):.2f}")
    
    print(f"\n📊 Volume:")
    print(f"   Current Volume: {result.get('current_volume', 0):,.2f}")
    print(f"   Volume MA: {result.get('volume_ma', 0):,.2f}")
    print(f"   RVOL: {result.get('rvol', 0):.2f}x")
    
    print(f"\n📏 Volatility:")
    print(f"   ATR: {result.get('atr', 0):.2f}")
    print(f"   OBV Change: {result.get('obv_change', 0):.2f}")
    
    print("\n" + "=" * 70)
