from typing import List
from src.models import Candle, MarketStructureResult, BottomAnalysis, MarketTrend, StructureEventType
from src.analysis.volume import VolumeEngine
from src.analysis.momentum import MomentumEngine
from src.analysis.liquidity import LiquidityEngine
from src.logger import logger

class BottomDetector:
    def __init__(self):
        self.volume_engine = VolumeEngine()
        self.momentum_engine = MomentumEngine()
        self.liquidity_engine = LiquidityEngine()

    def analyze(self, candles: List[Candle], structure: MarketStructureResult) -> BottomAnalysis:
        logger.debug("[BOTTOM] Running Bottom Formation Analysis...")
        
        vol_res = self.volume_engine.analyze(candles)
        mom_res = self.momentum_engine.analyze(candles)
        liq_res = self.liquidity_engine.analyze_sweep_and_reclaim(candles, structure.swing_lows)
        
        score = 0.0
        reasons = []
        
        # 1. Structure Shift (CHoCH or HL in downtrend)
        structure_shift = False
        if structure.trend in [MarketTrend.BEARISH, MarketTrend.UNKNOWN]:
            recent_events = structure.events[-5:] if structure.events else []
            if any(e.type in [StructureEventType.CHoCH, StructureEventType.HL] for e in recent_events):
                structure_shift = True
                score += 30
                reasons.append("Early structure shift (CHoCH/HL)")
        
        # 2. Liquidity Sweep + Reclaim
        if liq_res.sweep_detected and liq_res.reclaim_detected:
            score += 30
            reasons.append("Liquidity sweep and reclaim")
            
        # 3. Selling Exhaustion (Volume Climax at low)
        if vol_res.is_climax and structure.swing_lows and len(candles) >= 2:
            if candles[-2].low <= structure.swing_lows[-1].price * 1.02:
                score += 20
                reasons.append("Selling exhaustion (Volume climax)")
            
        # 4. Momentum Shift / Divergence
        momentum_shift = mom_res.is_bullish_divergence or mom_res.momentum_shift_bullish
        if momentum_shift:
            score += 20
            reasons.append("Momentum shift / Bullish divergence")

        # Cap score at 100
        score = min(100.0, score)
        
        if score >= 80: confidence = "STRONG"
        elif score >= 60: confidence = "MODERATE"
        elif score >= 30: confidence = "WEAK"
        else: confidence = "NONE"

        return BottomAnalysis(
            score=score,
            confidence_level=confidence,
            reasons=reasons,
            selling_exhaustion=vol_res.is_climax,
            liquidity_sweep=liq_res.sweep_detected,
            reclaim=liq_res.reclaim_detected,
            higher_low=any(e.type.value == "HL" for e in structure.events[-3:]) if structure.events else False,
            momentum_shift=momentum_shift,
            structure_shift=structure_shift
        )
