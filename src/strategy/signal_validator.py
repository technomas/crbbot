from typing import List, Optional
from src.models import SignalResult, SignalLevel, TradeSetup, MarketStructureResult, MarketTrend, Candle
from src.logger import logger

class SignalValidator:
    def validate(
        self, 
        signal: SignalResult, 
        h4_structure: MarketStructureResult, 
        m15_candles: List[Candle], 
        trade_setup: Optional[TradeSetup], 
        current_price: float
    ) -> SignalResult:
        
        if not trade_setup:
            signal.level = SignalLevel.NO_SIGNAL
            signal.risks.append("Invalid or missing trade setup")
            return signal
            
        if trade_setup.risk_reward_ratio < 1.5:
            signal.level = SignalLevel.NO_SIGNAL
            signal.risks.append(f"Poor Risk/Reward ratio: {trade_setup.risk_reward_ratio:.2f}")
            return signal
            
        if len(m15_candles) >= 20:
            min_recent_low = min(c.low for c in m15_candles[-20:])
            if current_price > 0 and min_recent_low > 0:
                pump_percentage = (current_price - min_recent_low) / min_recent_low
                if pump_percentage > 0.15:
                    signal.level = SignalLevel.NO_SIGNAL
                    signal.risks.append(f"Overextended: Pumped {pump_percentage*100:.1f}% recently")
                    return signal
                    
        if h4_structure.trend == MarketTrend.BEARISH and signal.score < 70.0:
            signal.level = SignalLevel.NO_SIGNAL
            signal.risks.append("HTF is bearish and signal score is not strong enough")
            return signal
            
        if signal.score >= 80.0:
            signal.level = SignalLevel.CONFIRMED_SETUP
        elif signal.score >= 65.0:
            signal.level = SignalLevel.EARLY_SETUP
        elif signal.score >= 45.0:
            signal.level = SignalLevel.WATCH
        else:
            signal.level = SignalLevel.NO_SIGNAL
            
        return signal
