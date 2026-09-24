from typing import Dict, Tuple, List
from src.models import BottomAnalysis, BreakoutResult, MarketStructureResult, MarketTrend, StructureEventType
from src.logger import logger

class ScoringEngine:
    def calculate_score(self, scoring_input: Dict) -> Tuple[float, List[str]]:
        score = 0.0
        reasons = []
        
        bottom: BottomAnalysis = scoring_input.get("bottom_analysis")
        breakout: BreakoutResult = scoring_input.get("breakout_result")
        h4_struct: MarketStructureResult = scoring_input.get("h4_structure")
        h1_struct: MarketStructureResult = scoring_input.get("h1_structure")
        
        if bottom:
            score += min(40.0, bottom.score * 0.4)
            if bottom.liquidity_sweep and bottom.reclaim:
                reasons.append("Strong liquidity sweep & reclaim")
            if bottom.momentum_shift:
                reasons.append("Momentum shift confirmed")
                
        if h4_struct.trend == MarketTrend.BULLISH:
            score += 15
            reasons.append("HTF (4H) is bullish")
        elif h4_struct.trend == MarketTrend.BEARISH:
            has_1h_choch = any(e.type == StructureEventType.CHoCH for e in h1_struct.events[-5:])
            if not has_1h_choch:
                score -= 20
                reasons.append("Warning: 4H bearish without 1H CHoCH")
                
        if h1_struct.trend == MarketTrend.BULLISH:
            score += 15
            reasons.append("MTF (1H) shifted bullish")
            
        if breakout:
            if breakout.is_genuine_breakout:
                score += 20
                reasons.append("Genuine resistance breakout")
            elif breakout.is_retest:
                score += 15
                reasons.append("Successful resistance retest")
            elif breakout.is_fake_breakout:
                score -= 15
                
        if bottom and bottom.confidence_level == "STRONG":
            score += 10
        elif bottom and bottom.confidence_level == "MODERATE":
            score += 5
            
        score = max(0.0, min(100.0, score))
        return score, reasons
