from typing import List
from src.models import Candle
from src.logger import logger

class MomentumAnalysisResult:
    def __init__(self):
        self.rsi: float = 50.0
        self.is_bullish_divergence: bool = False
        self.is_bearish_divergence: bool = False
        self.momentum_shift_bullish: bool = False

class MomentumEngine:
    def __init__(self, rsi_period: int = 14):
        self.rsi_period = rsi_period

    def _calculate_rsi(self, closes: List[float]) -> List[float]:
        rsi_list = [50.0] * len(closes)
        if len(closes) < self.rsi_period + 1:
            return rsi_list

        gains = []
        losses = []
        for i in range(1, len(closes)):
            change = closes[i] - closes[i-1]
            gains.append(max(0, change))
            losses.append(max(0, -change))

        avg_gain = sum(gains[:self.rsi_period]) / self.rsi_period
        avg_loss = sum(losses[:self.rsi_period]) / self.rsi_period

        for i in range(self.rsi_period, len(gains)):
            avg_gain = (avg_gain * (self.rsi_period - 1) + gains[i]) / self.rsi_period
            avg_loss = (avg_loss * (self.rsi_period - 1) + losses[i]) / self.rsi_period
            
            if avg_loss == 0:
                rsi_list[i+1] = 100.0
            else:
                rs = avg_gain / avg_loss
                rsi_list[i+1] = 100.0 - (100.0 / (1.0 + rs))
                
        return rsi_list

    def analyze(self, candles: List[Candle]) -> MomentumAnalysisResult:
        result = MomentumAnalysisResult()
        closes = [c.close for c in candles]
        rsi_values = self._calculate_rsi(closes)
        
        if not rsi_values:
            return result
            
        result.rsi = rsi_values[-2] # Last closed candle RSI
        
        # Simple Bullish Divergence Detection (Last 20 candles)
        # Price makes Lower Low, RSI makes Higher Low
        lookback = min(30, len(closes) - 2)
        if lookback > 10:
            recent_prices = closes[-lookback:]
            recent_rsi = rsi_values[-lookback:]
            
            # Find local lows (simple approach for demonstration)
            min_price_idx = recent_prices.index(min(recent_prices))
            if min_price_idx > 5 and min_price_idx < len(recent_prices) - 5:
                # Compare first half low with second half low
                first_half_min_price = min(recent_prices[:min_price_idx])
                second_half_min_price = min(recent_prices[min_price_idx:])
                
                first_half_min_rsi = min(recent_rsi[:min_price_idx])
                second_half_min_rsi = min(recent_rsi[min_price_idx:])
                
                if second_half_min_price < first_half_min_price and second_half_min_rsi > first_half_min_rsi:
                    result.is_bullish_divergence = True
                    
        # Momentum Shift: RSI crossing above 40 from below 30 recently
        if result.rsi > 45 and rsi_values[-5] < 35:
            result.momentum_shift_bullish = True

        logger.debug(f"[MOMENTUM] RSI: {result.rsi:.1f}, Div: {result.is_bullish_divergence}")
        return result
