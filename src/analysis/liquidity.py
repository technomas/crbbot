from typing import List
from src.models import Candle, SwingPoint
from src.logger import logger

class LiquidityAnalysisResult:
    def __init__(self):
        self.sweep_detected: bool = False
        self.reclaim_detected: bool = False
        self.sweep_price: float = 0.0

class LiquidityEngine:
    def analyze_sweep_and_reclaim(self, candles: List[Candle], recent_swing_lows: List[SwingPoint]) -> LiquidityAnalysisResult:
        result = LiquidityAnalysisResult()
        if not recent_swing_lows or len(candles) < 3:
            return result

        last_swing_low = recent_swing_lows[-1]
        
        # Check the last 3 closed candles for a sweep and reclaim
        # A sweep happens when price goes below swing low but closes above it
        for i in range(-4, -1): # Look at last 3 closed candles
            candle = candles[i]
            if candle.low < last_swing_low.price and candle.close > last_swing_low.price:
                result.sweep_detected = True
                result.sweep_price = candle.low
                
                # Check if subsequent candles reclaimed and held
                for j in range(i+1, -1):
                    if candles[j].close > last_swing_low.price:
                        result.reclaim_detected = True
                        break
                        
        logger.debug(f"[LIQUIDITY] Sweep: {result.sweep_detected}, Reclaim: {result.reclaim_detected}")
        return result
