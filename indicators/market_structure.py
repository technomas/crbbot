"""
==============================================================================
Crypto Signal Bot - Market Structure Analysis
==============================================================================
اكتشاف هيكل السوق:
- Swing Points (Swing Highs, Swing Lows)
- Support & Resistance Levels
- Higher Highs, Higher Lows, Lower Highs, Lower Lows
==============================================================================
"""

import pandas as pd
from typing import List, Tuple, Dict, Optional, Any
import logging

logger = logging.getLogger(__name__)


class SwingPointDetector:
    """
    كاشف نقاط التأرجح (Swing Points)
    
    Swing High: شمعة ذات high أعلى من n شموع يسار و n شموع يمين
    Swing Low: شمعة ذات low أدنى من n شموع يسار و n شموع يمين
    
    الاستخدام:
        detector = SwingPointDetector(left_bars=5, right_bars=5)
        highs, lows = detector.detect(df)
    """
    
    def __init__(self, left_bars: int = 5, right_bars: int = 5):
        """
        Args:
            left_bars: عدد الشموع على اليسار للمقارنة
            right_bars: عدد الشموع على اليمين للمقارنة
        """
        self.left_bars = left_bars
        self.right_bars = right_bars
    
    def detect(self, df: pd.DataFrame) -> Tuple[List[float], List[float]]:
        """
        اكتشاف نقاط التأرجح
        
        Args:
            df: DataFrame يحتوي على high, low
        
        Returns:
            (swing_highs, swing_lows) - قوائم بالأسعار
        """
        if len(df) < self.left_bars + self.right_bars + 1:
            return [], []
        
        swing_highs = []
        swing_lows = []
        
        highs = df["high"].values
        lows = df["low"].values
        
        # نتخطى الشموع الأولى والأخيرة لتجنب المشاكل
        start_idx = self.left_bars
        end_idx = len(df) - self.right_bars
        
        for i in range(start_idx, end_idx):
            # ── فحص Swing High ──
            is_swing_high = True
            current_high = highs[i]
            
            # مقارنة مع اليسار
            for j in range(1, self.left_bars + 1):
                if highs[i - j] >= current_high:
                    is_swing_high = False
                    break
            
            # مقارنة مع اليمين
            if is_swing_high:
                for j in range(1, self.right_bars + 1):
                    if highs[i + j] >= current_high:
                        is_swing_high = False
                        break
            
            if is_swing_high:
                swing_highs.append(float(current_high))
            
            # ── فحص Swing Low ──
            is_swing_low = True
            current_low = lows[i]
            
            # مقارنة مع اليسار
            for j in range(1, self.left_bars + 1):
                if lows[i - j] <= current_low:
                    is_swing_low = False
                    break
            
            # مقارنة مع اليمين
            if is_swing_low:
                for j in range(1, self.right_bars + 1):
                    if lows[i + j] <= current_low:
                        is_swing_low = False
                        break
            
            if is_swing_low:
                swing_lows.append(float(current_low))
        
        logger.debug(f"Detected {len(swing_highs)} swing highs, {len(swing_lows)} swing lows")
        return swing_highs, swing_lows


class SupportResistanceDetector:
    """
    كاشف مستويات الدعم والمقاومة
    
    يعتمد على:
    - Swing Points المكتشفة
    - تجميع المستويات القريبة معاً (clustering)
    - ترجيح حسب عدد مرات اللمس
    """
    
    def __init__(self, cluster_threshold_percent: float = 0.5):
        """
        Args:
            cluster_threshold_percent: النسبة المئوية لتجميع المستويات القريبة
                (مثلاً: 0.5% يعني أن المستويات ضمن 0.5% من بعضها تُعتبر مستوى واحد)
        """
        self.cluster_threshold = cluster_threshold_percent / 100
    
    def detect(
        self,
        swing_highs: List[float],
        swing_lows: List[float],
        current_price: float,
    ) -> Tuple[List[float], List[float]]:
        """
        اكتشاف مستويات الدعم والمقاومة
        
        Args:
            swing_highs: قائمة Swing Highs
            swing_lows: قائمة Swing Lows
            current_price: السعر الحالي
        
        Returns:
            (support_levels, resistance_levels)
            - support_levels: مستويات أقل من السعر الحالي
            - resistance_levels: مستويات أعلى من السعر الحالي
        """
        # دمج جميع النقاط
        all_points = swing_highs + swing_lows
        
        if not all_points:
            return [], []
        
        # ترتيب النقاط
        all_points.sort()
        
        # تجميع النقاط القريبة
        clusters = self._cluster_levels(all_points)
        
        # تقسيم إلى دعم ومقاومة بناءً على السعر الحالي
        support_levels = []
        resistance_levels = []
        
        for cluster_price in clusters:
            if cluster_price < current_price:
                support_levels.append(cluster_price)
            else:
                resistance_levels.append(cluster_price)
        
        # ترتيب: الدعم من الأقرب للأبعد، المقاومة من الأقرب للأبعد
        support_levels.sort(reverse=True)  # تنازلي
        resistance_levels.sort()  # تصاعدي
        
        # الحد الأقصى 5 مستويات لكل نوع
        support_levels = support_levels[:5]
        resistance_levels = resistance_levels[:5]
        
        logger.debug(
            f"Detected {len(support_levels)} support levels, "
            f"{len(resistance_levels)} resistance levels"
        )
        
        return support_levels, resistance_levels
    
    def _cluster_levels(self, levels: List[float]) -> List[float]:
        """تجميع المستويات القريبة في مستوى واحد"""
        if not levels:
            return []
        
        clusters = []
        current_cluster = [levels[0]]
        
        for i in range(1, len(levels)):
            current_price = levels[i]
            cluster_center = sum(current_cluster) / len(current_cluster)
            
            # إذا كان المستوى ضمن العتبة، نضيفه للـ cluster الحالي
            if abs(current_price - cluster_center) / cluster_center <= self.cluster_threshold:
                current_cluster.append(current_price)
            else:
                # cluster جديد
                clusters.append(sum(current_cluster) / len(current_cluster))
                current_cluster = [current_price]
        
        # إضافة آخر cluster
        if current_cluster:
            clusters.append(sum(current_cluster) / len(current_cluster))
        
        return clusters


class MarketStructureAnalyzer:
    """
    محلل هيكل السوق الشامل
    
    يجمع بين:
    - SwingPointDetector
    - SupportResistanceDetector
    - تحليل HH/HL/LH/LL
    """
    
    def __init__(self, left_bars: int = 5, right_bars: int = 5):
        self.swing_detector = SwingPointDetector(left_bars, right_bars)
        self.sr_detector = SupportResistanceDetector()
    
    def analyze(
        self,
        df: pd.DataFrame,
    ) -> Dict[str, Any]:
        """
        تحليل هيكل السوق الكامل
        
        Args:
            df: DataFrame بـ OHLCV
        
        Returns:
            {
                "swing_highs": [...],
                "swing_lows": [...],
                "support_levels": [...],
                "resistance_levels": [...],
                "has_higher_highs": bool,
                "has_higher_lows": bool,
                "has_lower_highs": bool,
                "has_lower_lows": bool,
            }
        """
        result = {
            "swing_highs": [],
            "swing_lows": [],
            "support_levels": [],
            "resistance_levels": [],
            "has_higher_highs": False,
            "has_higher_lows": False,
            "has_lower_highs": False,
            "has_lower_lows": False,
        }
        
        if len(df) < 20:
            return result
        
        try:
            # 1. اكتشاف Swing Points
            swing_highs, swing_lows = self.swing_detector.detect(df)
            result["swing_highs"] = swing_highs
            result["swing_lows"] = swing_lows
            
            # 2. اكتشاف S/R
            current_price = float(df["close"].iloc[-1])
            support, resistance = self.sr_detector.detect(
                swing_highs, swing_lows, current_price
            )
            result["support_levels"] = support
            result["resistance_levels"] = resistance
            
            # 3. تحليل HH/HL/LH/LL
            if len(swing_highs) >= 2:
                result["has_higher_highs"] = swing_highs[-1] > swing_highs[-2]
                result["has_lower_highs"] = swing_highs[-1] < swing_highs[-2]
            
            if len(swing_lows) >= 2:
                result["has_higher_lows"] = swing_lows[-1] > swing_lows[-2]
                result["has_lower_lows"] = swing_lows[-1] < swing_lows[-2]
            
        except Exception as e:
            logger.error(f"❌ Error analyzing market structure: {e}")
        
        return result


# ═══════════════════════════════════════════════════════════════════════════
# Testing
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 70)
    print("🏗️ Market Structure - Test")
    print("=" * 70)
    
    # بيانات وهمية صاعدة
    import random
    random.seed(42)
    
    from indicators.technical import TechnicalIndicators
    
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
    
    analyzer = MarketStructureAnalyzer(left_bars=5, right_bars=5)
    result = analyzer.analyze(df)
    
    print(f"\n📊 Market Structure Analysis:")
    print(f"   Swing Highs: {len(result['swing_highs'])}")
    print(f"   Swing Lows: {len(result['swing_lows'])}")
    print(f"\n   Support Levels ({len(result['support_levels'])}):")
    for i, level in enumerate(result['support_levels'][:3], 1):
        print(f"     {i}. ${level:.2f}")
    print(f"\n   Resistance Levels ({len(result['resistance_levels'])}):")
    for i, level in enumerate(result['resistance_levels'][:3], 1):
        print(f"     {i}. ${level:.2f}")
    
    print(f"\n📈 Trend Structure:")
    print(f"   Higher Highs: {'✅' if result['has_higher_highs'] else '❌'}")
    print(f"   Higher Lows: {'✅' if result['has_higher_lows'] else '❌'}")
    print(f"   Lower Highs: {'⚠️' if result['has_lower_highs'] else '❌'}")
    print(f"   Lower Lows: {'⚠️' if result['has_lower_lows'] else '❌'}")
    
    print("\n" + "=" * 70)
