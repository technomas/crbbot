from typing import List, Optional
from src.models import Candle, MarketStructureResult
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
        
        recent_highs = sorted(structure.swing_highs, key=lambda x: x.index, reverse=True)
        if not recent_highs: 
            return result
            
        resistance = recent_highs[0].price
        body_size = abs(last_closed.close - last_closed.open)
        total_range = last_closed.high - last_closed.low
        
        if total_range == 0:
            return result
            
        body_ratio = body_size / total_range
        
        if last_closed.close > resistance and last_closed.open < resistance:
            if body_ratio > 0.5:
                result.is_genuine_breakout = True
                result.broken_resistance = resistance
            else:
                result.is_fake_breakout = True
                
        return result
