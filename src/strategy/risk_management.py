from typing import List, Optional
from src.models import Candle, MarketStructureResult, TradeSetup
from src.logger import logger

class RiskManager:
    def __init__(self, atr_period: int = 14):
        self.atr_period = atr_period

    def _calculate_atr(self, candles: List[Candle]) -> float:
        if len(candles) < self.atr_period + 1:
            return 0.0
        
        trs = []
        for i in range(1, len(candles)):
            high = candles[i].high
            low = candles[i].low
            prev_close = candles[i-1].close
            
            tr1 = high - low
            tr2 = abs(high - prev_close)
            tr3 = abs(low - prev_close)
            trs.append(max(tr1, tr2, tr3))
            
        atr = sum(trs[-self.atr_period:]) / self.atr_period
        return atr

    def calculate_trade_levels(
        self, 
        candles: List[Candle], 
        structure: MarketStructureResult, 
        current_price: float
    ) -> Optional[TradeSetup]:
        if not candles or not structure.swing_lows:
            logger.warning("[RISK] Insufficient data for risk calculation.")
            return None

        atr = self._calculate_atr(candles)
        if atr <= 0:
            atr = current_price * 0.02  # Fallback 2%

        # Stop Loss: Below the most recent confirmed swing low minus 1 ATR buffer
        recent_swing_lows = sorted(structure.swing_lows, key=lambda x: x.index, reverse=True)
        base_sl = recent_swing_lows[0].price
        stop_loss = base_sl - (atr * 1.0)
        
        # Ensure SL is logically below current price
        if stop_loss >= current_price:
            stop_loss = current_price - (atr * 1.5)

        # Entry Zone
        entry_zone_low = current_price * 0.998
        entry_zone_high = current_price * 1.002
        
        risk = entry_zone_high - stop_loss
        if risk <= 0:
            return None

        # Take Profits
        recent_swing_highs = sorted(structure.swing_highs, key=lambda x: x.index, reverse=True)
        structural_tp1 = recent_swing_highs[0].price if recent_swing_highs else entry_zone_high + (risk * 1.5)
        
        tp1 = max(entry_zone_high + (risk * 1.5), structural_tp1)
        tp2 = entry_zone_high + (risk * 2.5)
        tp3 = entry_zone_high + (risk * 4.0)
        
        reward = tp2 - entry_zone_high
        rr_ratio = reward / risk if risk > 0 else 0.0

        return TradeSetup(
            entry_zone_low=entry_zone_low,
            entry_zone_high=entry_zone_high,
            stop_loss=stop_loss,
            tp1=tp1,
            tp2=tp2,
            tp3=tp3,
            risk_reward_ratio=rr_ratio,
            atr=atr
          )
