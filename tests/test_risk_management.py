import pytest
from datetime import datetime, timedelta
from src.models import Candle, MarketStructureResult, MarketTrend, SwingPoint, SwingType
from src.strategy.risk_management import RiskManager

def make_candle(high, low, close, idx):
    return Candle(timestamp=datetime.now()+timedelta(hours=idx), open=100, high=high, low=low, close=close, volume=100, quote_volume=1000)

def test_risk_management_calculates_rr():
    candles = [make_candle(110, 90, 100, i) for i in range(20)]
    # Current price 100.
    # Swing low at 90. SL should be below 90.
    # Swing high at 110. TP1 should be 110.
    
    from src.models import StructureEvent
    struct = MarketStructureResult(
        trend=MarketTrend.BULLISH,
        swing_highs=[SwingPoint(type=SwingType.HIGH, price=110.0, index=10, timestamp=datetime.now())],
        swing_lows=[SwingPoint(type=SwingType.LOW, price=90.0, index=5, timestamp=datetime.now())],
        events=[]
    )
    
    rm = RiskManager()
    setup = rm.calculate_trade_levels(candles, struct, current_price=100.0)
    
    assert setup is not None
    assert setup.stop_loss < 90.0
    assert setup.tp1 == 110.0
    assert setup.risk_reward_ratio > 0
