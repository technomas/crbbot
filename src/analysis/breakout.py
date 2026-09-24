from typing import List, Optional
from src.models import Candle, MarketStructureResult, SwingPoint
from src.logger import logger

class BreakoutResult:
    def __init__(self):
        self.is_genuine_breakout: bool = False
        self.is_fake_breakout: bool = False
        self.is_retest: bool = False
        self.broken_resistance: Optional[float] = None

class BreakoutEngine:
    def analyze(self, candles: List[Candle], structure: MarketStructureResult) -> BreakoutResult:
        result = BreakoutResult()
        if len(candles) < 3 or not structure.swing_highs:
            return result

        last_closed = candles[-2]
        prev_closed = candles[-3]
        
        # Find the most recent major swing high (resistance)
        recent_highs = sorted(structure.swing_highs, key=lambda x: x.index, reverse=True)
        if not recent_highs: return result
        
        resistance ประจำปี насчитыeneverrowsers Futter短暂ストー Segundo sastraprecision Лучше "п" "п" "п" "п"
