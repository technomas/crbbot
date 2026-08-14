"""
==============================================================================
Crypto Signal Bot - Pattern Detection
==============================================================================
اكتشاف الأنماط الفنية المتقدمة:
- Break of Structure (BOS)
- Liquidity Sweep
- Bullish Divergence (Price vs RSI)
==============================================================================
"""

import pandas as pd
from typing import List, Dict, Any, Tuple
import logging

logger = logging.getLogger(__name__)


class BOSDetector:
    """
    كاشف كسر الهيكل (Break of Structure)
    
    BOS صاعد: السعر يكسر آخر Swing High من الأعلى
    BOS هابط: السعر يكسر آخر Swing Low من الأسفل
    """
    
    def detect(
        self,
        current_price: float,
        swing_highs: List[float],
        swing_lows: List[float],
    ) -> Dict[str, Any]:
        """
        اكتشاف BOS
        
        Returns:
            {
                "has_bullish_bos": bool,
                "has_bearish_bos": bool,
                "bos_level": float,  # المستوى المكسور
            }
        """
        result = {
            "has_bullish_bos": False,
            "has_bearish_bos": False,
            "bos_level": None,
        }
        
        if not swing_highs or not swing_lows:
            return result
        
        last_swing_high = swing_highs[-1]
        last_swing_low = swing_lows[-1]
        
        # BOS صاعد: السعر فوق آخر Swing High
        if current_price > last_swing_high:
            result["has_bullish_bos"] = True
            result["bos_level"] = last_swing_high
        
        # BOS هابط: السعر تحت آخر Swing Low
        elif current_price < last_swing_low:
            result["has_bearish_bos"] = True
            result["bos_level"] = last_swing_low
        
        return result


class LiquiditySweepDetector:
    """
    كاشف كنس السيولة
    
    Sweep: السعر يكسر مستوى دعم/مقاومة مهم ثم يعود بسرعة
    (يحدث عندما يتم تصفية الـ Stop Losses ثم يرتد السعر)
    
    Bullish Sweep: السعر ينزل تحت Swing Low ثم يغلق فوقه
    Bearish Sweep: السعر يصعد فوق Swing High ثم يغلق تحته
    """
    
    def detect(
        self,
        df: pd.DataFrame,
        swing_lows: List[float],
        swing_highs: List[float],
    ) -> Dict[str, Any]:
        """
        اكتشاف كنس السيولة
        
        Args:
            df: DataFrame بالشموع
            swing_lows: مستويات الدعم السابقة
            swing_highs: مستويات المقاومة السابقة
        
        Returns:
            {
                "has_bullish_sweep": bool,
                "has_bearish_sweep": bool,
                "sweep_level": float,
            }
        """
        result = {
            "has_bullish_sweep": False,
            "has_bearish_sweep": False,
            "sweep_level": None,
        }
        
        if len(df) < 2 or not swing_lows:
            return result
        
        # آخر شمعتين
        prev_candle = df.iloc[-2]
        curr_candle = df.iloc[-1]
        
        # Bullish Sweep: الشمعة السابقة كسرت Swing Low والحالية أغلقت فوقه
        for level in reversed(swing_lows[-3:]):  # آخر 3 مستويات
            if (prev_candle["low"] < level and 
                curr_candle["close"] > level and
                curr_candle["close"] > prev_candle["close"]):
                result["has_bullish_sweep"] = True
                result["sweep_level"] = level
                break
        
        # Bearish Sweep: الشمعة السابقة كسرت Swing High والحالية أغلقت تحته
        if swing_highs:
            for level in reversed(swing_highs[-3:]):
                if (prev_candle["high"] > level and
                    curr_candle["close"] < level and
                    curr_candle["close"] < prev_candle["close"]):
                    result["has_bearish_sweep"] = True
                    result["sweep_level"] = level
                    break
        
        return result


class DivergenceDetector:
    """
    كاشف الانحراف (Divergence)
    
    Bullish Divergence: السعر يصنع Lower Low لكن RSI يصنع Higher Low
    Bearish Divergence: السعر يصنع Higher High لكن RSI يصنع Lower High
    """
    
    def detect(
        self,
        df: pd.DataFrame,
        lookback: int = 50,
    ) -> Dict[str, bool]:
        """
        اكتشاف الانحراف
        
        Args:
            df: DataFrame مع عمود RSI
            lookback: عدد الشموع للرجوع للخلف
        
        Returns:
            {
                "has_bullish_divergence": bool,
                "has_bearish_divergence": bool,
            }
        """
        result = {
            "has_bullish_divergence": False,
            "has_bearish_divergence": False,
        }
        
        rsi_col = [c for c in df.columns if c.startswith("RSI_")]
        if not rsi_col:
            return result
        
        rsi_col = rsi_col[0]
        
        if len(df) < lookback:
            return result
        
        # آخر n شمعة
        recent_df = df.tail(lookback)
        
        try:
            # إيجاد القمم والقيعان الأخيرة
            closes = recent_df["close"].values
            rsi_values = recent_df[rsi_col].values
            
            # البحث عن قاعين متتاليين في آخر 20 شمعة
            recent_closes = closes[-20:]
            recent_rsi = rsi_values[-20:]
            
            # إيجاد القاع الأول (الأدنى في النصف الأول)
            first_half_idx = len(recent_closes) // 2
            first_low_idx = min(range(first_half_idx), key=lambda i: recent_closes[i])
            
            # إيجاد القاع الثاني (الأدنى في النصف الثاني)
            second_low_idx = min(
                range(first_half_idx, len(recent_closes)),
                key=lambda i: recent_closes[i]
            )
            
            # Bullish Divergence
            if (recent_closes[second_low_idx] < recent_closes[first_low_idx] and
                recent_rsi[second_low_idx] > recent_rsi[first_low_idx]):
                result["has_bullish_divergence"] = True
            
            # البحث عن قمتين متتاليتين
            first_high_idx = max(range(first_half_idx), key=lambda i: recent_closes[i])
            second_high_idx = max(
                range(first_half_idx, len(recent_closes)),
                key=lambda i: recent_closes[i]
            )
            
            # Bearish Divergence
            if (recent_closes[second_high_idx] > recent_closes[first_high_idx] and
                recent_rsi[second_high_idx] < recent_rsi[first_high_idx]):
                result["has_bearish_divergence"] = True
        
        except Exception as e:
            logger.warning(f"⚠️ Error detecting divergence: {e}")
        
        return result


class PatternDetector:
    """
    كاشف الأنماط الشامل
    
    يجمع بين BOS و Liquidity Sweep و Divergence
    """
    
    def __init__(self):
        self.bos_detector = BOSDetector()
        self.sweep_detector = LiquiditySweepDetector()
        self.divergence_detector = DivergenceDetector()
    
    def detect_all(
        self,
        df: pd.DataFrame,
        swing_highs: List[float],
        swing_lows: List[float],
    ) -> Dict[str, Any]:
        """
        اكتشاف جميع الأنماط
        
        Returns:
            dict بكل الأنماط المكتشفة
        """
        current_price = float(df["close"].iloc[-1])
        
        # BOS
        bos_result = self.bos_detector.detect(current_price, swing_highs, swing_lows)
        
        # Liquidity Sweep
        sweep_result = self.sweep_detector.detect(df, swing_lows, swing_highs)
        
        # Divergence
        div_result = self.divergence_detector.detect(df)
        
        return {
            **bos_result,
            **sweep_result,
            **div_result,
        }


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("🎭 Pattern Detection - Test")
    print("=" * 70)
    
    # بيانات صاعدة
    import random
    random.seed(42)
    
    from indicators.technical import TechnicalIndicators
    from indicators.market_structure import MarketStructureAnalyzer
    
    klines = []
    base_price = 100.0
    for i in range(250):
        price = base_price + i * 0.5 + random.uniform(-5, 5)
        klines.append([
            i * 3600000,
            price - 1,
            price + 2,
            price - 3,
            price,
            random.uniform(1000, 5000),
        ])
    
    ti = TechnicalIndicators()
    df = ti.klines_to_dataframe(klines)
    ti.calculate_all(df)  # لحساب RSI
    
    analyzer = MarketStructureAnalyzer()
    structure = analyzer.analyze(df)
    
    detector = PatternDetector()
    patterns = detector.detect_all(
        df,
        structure["swing_highs"],
        structure["swing_lows"],
    )
    
    print(f"\n🎭 Pattern Detection Results:")
    print(f"   Bullish BOS: {'✅' if patterns['has_bullish_bos'] else '❌'}")
    print(f"   Bearish BOS: {'⚠️' if patterns['has_bearish_bos'] else '❌'}")
    print(f"   Bullish Sweep: {'✅' if patterns['has_bullish_sweep'] else '❌'}")
    print(f"   Bearish Sweep: {'⚠️' if patterns['has_bearish_sweep'] else '❌'}")
    print(f"   Bullish Divergence: {'✅' if patterns['has_bullish_divergence'] else '❌'}")
    print(f"   Bearish Divergence: {'⚠️' if patterns['has_bearish_divergence'] else '❌'}")
    
    if patterns.get('bos_level'):
        print(f"\n   BOS Level: ${patterns['bos_level']:.2f}")
    if patterns.get('sweep_level'):
        print(f"   Sweep Level: ${patterns['sweep_level']:.2f}")
    
    print("\n" + "=" * 70)
