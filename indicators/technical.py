"""
==============================================================================
Crypto Signal Bot - Technical Indicators (Pure pandas/numpy)
==============================================================================
حساب المؤشرات الفنية يدوياً بدون pandas-ta (أكثر موثوقية)

المؤشرات:
- EMA (50, 200)
- RSI (14) - Wilder's method
- ATR (14) - Wilder's method
- MACD (12, 26, 9)
- OBV
- Stochastic RSI
- Volume MA + RVOL
==============================================================================
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Any
import logging

logger = logging.getLogger(__name__)


class TechnicalIndicators:
    """حاسبة المؤشرات الفنية (بدون pandas-ta)"""
    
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
    
    # ─────────────────────────────────────────────────────────────────────
    # Data Conversion
    # ─────────────────────────────────────────────────────────────────────
    
    @staticmethod
    def klines_to_dataframe(klines: List[List]) -> pd.DataFrame:
        """تحويل Klines إلى DataFrame"""
        if not klines:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        
        df = pd.DataFrame(
            klines,
            columns=["timestamp", "open", "high", "low", "close", "volume"]
        )
        
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        df.set_index("timestamp", inplace=True)
        df.dropna(inplace=True)
        
        return df
    
    # ─────────────────────────────────────────────────────────────────────
    # Indicator Calculations (Pure pandas/numpy)
    # ─────────────────────────────────────────────────────────────────────
    
    @staticmethod
    def _ema(series: pd.Series, period: int) -> pd.Series:
        """Exponential Moving Average"""
        return series.ewm(span=period, adjust=False).mean()
    
    @staticmethod
    def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
        """RSI بطريقة Wilder"""
        delta = series.diff()
        
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        
        # Wilder's smoothing
        avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
        
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        
        # معالجة القسمة على صفر
        rsi = rsi.fillna(100).where(avg_loss != 0, 100)
        rsi = rsi.where(avg_gain != 0, 0)
        
        return rsi
    
    @staticmethod
    def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """ATR بطريقة Wilder"""
        high = df["high"]
        low = df["low"]
        prev_close = df["close"].shift(1)
        
        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()
        
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        atr = tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
        return atr
    
    def _macd(self, series: pd.Series):
        """MACD: (macd_line, signal_line)"""
        ema_fast = self._ema(series, self.macd_fast)
        ema_slow = self._ema(series, self.macd_slow)
        
        macd_line = ema_fast - ema_slow
        signal_line = self._ema(macd_line, self.macd_signal)
        
        return macd_line, signal_line
    
    @staticmethod
    def _obv(df: pd.DataFrame) -> pd.Series:
        """On-Balance Volume"""
        direction = np.sign(df["close"].diff()).fillna(0)
        obv = (direction * df["volume"]).cumsum()
        return obv
    
    def _stoch_rsi(self, series: pd.Series):
        """Stochastic RSI: (k, d)"""
        rsi = self._rsi(series, self.stoch_period)
        
        lowest = rsi.rolling(self.stoch_period).min()
        highest = rsi.rolling(self.stoch_period).max()
        
        range_ = (highest - lowest).replace(0, np.nan)
        stoch = ((rsi - lowest) / range_) * 100
        
        k = stoch.rolling(self.stoch_k).mean()
        d = k.rolling(self.stoch_d).mean()
        
        return k, d
    
    # ─────────────────────────────────────────────────────────────────────
    # Main Calculation
    # ─────────────────────────────────────────────────────────────────────
    
    def calculate_all(self, df: pd.DataFrame) -> Dict[str, Any]:
        """حساب جميع المؤشرات وإرجاع آخر قيمة لكل مؤشر"""
        min_required = max(self.ema_slow, self.rsi_period, self.atr_period) + 10
        
        if df.empty or len(df) < min_required:
            logger.warning("⚠️ Insufficient data for indicators")
            return {}
        
        result = {}
        close = df["close"]
        
        try:
            # ── 1. EMA ──
            ema_fast_series = self._ema(close, self.ema_fast)
            ema_slow_series = self._ema(close, self.ema_slow)
            
            result["ema_fast"] = float(ema_fast_series.iloc[-1])
            result["ema_slow"] = float(ema_slow_series.iloc[-1])
            
            # ── 2. RSI ──
            rsi_series = self._rsi(close, self.rsi_period)
            result["rsi"] = float(rsi_series.iloc[-1])
            result["rsi_last_3"] = [float(v) for v in rsi_series.tail(3).values]
            
            # إضافة عمود RSI للـ df (يحتاجه PatternDetector للـ divergence)
            df[f"RSI_{self.rsi_period}"] = rsi_series
            
            # ── 3. ATR ──
            atr_series = self._atr(df, self.atr_period)
            result["atr"] = float(atr_series.iloc[-1])
            
            # ── 4. MACD ──
            macd_line, signal_line = self._macd(close)
            result["macd"] = float(macd_line.iloc[-1])
            result["macd_signal"] = float(signal_line.iloc[-1])
            
            # ── 5. OBV ──
            obv_series = self._obv(df)
            result["obv"] = float(obv_series.iloc[-1])
            if len(obv_series) >= 2:
                result["obv_change"] = float(obv_series.iloc[-1] - obv_series.iloc[-2])
            else:
                result["obv_change"] = 0.0
            
            # ── 6. Stochastic RSI ──
            stoch_k, stoch_d = self._stoch_rsi(close)
            if not pd.isna(stoch_k.iloc[-1]):
                result["stoch_rsi_k"] = float(stoch_k.iloc[-1])
            if not pd.isna(stoch_d.iloc[-1]):
                result["stoch_rsi_d"] = float(stoch_d.iloc[-1])
            
            # ── 7. Volume MA + RVOL ──
            volume_ma = df["volume"].rolling(window=self.volume_ma_period).mean()
            result["volume_ma"] = float(volume_ma.iloc[-1])
            result["current_volume"] = float(df["volume"].iloc[-1])
            
            if result["volume_ma"] > 0:
                result["rvol"] = result["current_volume"] / result["volume_ma"]
            
            # ── 8. معلومات إضافية ──
            result["current_price"] = float(close.iloc[-1])
            result["data_points"] = len(df)
        
        except Exception as e:
            logger.error(f"❌ Error calculating indicators: {e}")
        
        return result
    
    def calculate_for_all_timeframes(
        self,
        klines_dict: Dict[str, List[List]],
    ) -> Dict[str, Dict[str, Any]]:
        """حساب المؤشرات لجميع الأطر الزمنية"""
        results = {}
        
        for tf, klines in klines_dict.items():
            if not klines:
                results[tf] = {}
                continue
            
            try:
                df = self.klines_to_dataframe(klines)
                
                if len(df) < 50:
                    logger.warning(f"⚠️ Insufficient data for {tf}")
                    results[tf] = {}
                    continue
                
                results[tf] = self.calculate_all(df)
            
            except Exception as e:
                logger.error(f"❌ Failed indicators for {tf}: {e}")
                results[tf] = {}
        
        return results


def calculate_all_indicators(klines: List[List]) -> Dict[str, Any]:
    """دالة مساعدة"""
    ti = TechnicalIndicators()
    df = ti.klines_to_dataframe(klines)
    return ti.calculate_all(df)


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("🔬 Technical Indicators (Pure pandas) - Test")
    print("=" * 70)
    
    import random
    random.seed(42)
    
    klines = []
    base_price = 60000.0
    for i in range(250):
        price = base_price + random.uniform(-500, 600)
        klines.append([
            i * 3600000,
            price,
            price + random.uniform(0, 200),
            price - random.uniform(0, 200),
            price + random.uniform(-100, 100),
            random.uniform(1000, 5000),
        ])
    
    ti = TechnicalIndicators()
    df = ti.klines_to_dataframe(klines)
    result = ti.calculate_all(df)
    
    print("\n📊 Results:")
    print(f"   Data Points: {result.get('data_points')}")
    print(f"   Price: ${result.get('current_price', 0):,.2f}")
    print(f"   EMA50: ${result.get('ema_fast', 0):,.2f}")
    print(f"   EMA200: ${result.get('ema_slow', 0):,.2f}")
    print(f"   RSI: {result.get('rsi', 0):.2f}")
    print(f"   ATR: {result.get('atr', 0):.2f}")
    print(f"   MACD: {result.get('macd', 0):.2f}")
    print(f"   RVOL: {result.get('rvol', 0):.2f}x")
    
    print("\n✅ Test completed (no pandas-ta needed!)")
