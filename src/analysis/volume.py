from typing import List
from src.models import Candle
from src.logger import logger
import math

class VolumeAnalysisResult:
    def __init__(self):
        self.rvol: float = 0.0  # Relative Volume
        self.is_expansion: bool = False
        self.is_climax: bool = False
        self.is_abnormal: bool = False

class VolumeEngine:
    def __init__(self, lookback_period: int = 20, climax_std_dev: float = 2.5):
        self.lookback_period = lookback_period
        self.climax_std_dev = climax_std_dev

    def analyze(self, candles: List[Candle]) -> VolumeAnalysisResult:
        result = VolumeAnalysisResult()
        if len(candles) < self.lookback_period + 1:
            return result

        # We analyze the last CLOSED candle (index -2) to avoid current candle noise
        target_idx = -2 
        target_vol = candles[target_idx].volume
        
        # Calculate average volume of the previous N candles (excluding the target)
        lookback_vols = [c.volume for c in candles[target_idx - self.lookback_period:target_idx]]
        avg_vol = sum(lookback_vols) / len(lookback_vols) if lookback_vols else 1
        
        if avg_vol == 0: avg_vol = 1
        result.rvol = target_vol / avg_vol
        
        # Standard Deviation for Abnormal/Climax detection
        variance = sum((v - avg_vol) ** 2 for v in lookback_vols) / len(lookback_vols)
        std_dev = math.sqrt(variance)
        
        climax_threshold = avg_vol + (self.climax_std_dev * std_dev)
        
        if result.rvol > 2.0:
            result.is_expansion = True
            
        if target_vol > climax_threshold:
            result.is_climax = True
            result.is_abnormal = True
            
        logger.debug(f"[VOLUME] RVOL: {result.rvol:.2f}, Expansion: {result.is_expansion}, Climax: {result.is_climax}")
        return result
