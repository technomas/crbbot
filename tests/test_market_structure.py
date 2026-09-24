import pytest
from datetime import datetime, timedelta
from src.models import Candle
from src.analysis.market_structure import MarketStructureEngine

def make_candle(open_, high, low, close, idx):
    return Candle(
        timestamp=datetime.now() + timedelta(hours=idx),
        open=open_, high=high, low=low, close=close, volume=100.0, quote_volume=1000.0
    )

def test_swing_detection_no_future_leakage():
    # Create a simple V-shape: 10, 8, 6, 8, 10
    candles = [
        make_candle(10, 10, 10, 10, 0),
        make_candle(10, 10, 8, 8, 1),
        make_candle(8, 8, 6, 6, 2),  # Swing Low
        make_candle(6, 8, 6, 8, 3),
        make_candle(8, 10, 8, 10, 4)
    ]
    
    engine = MarketStructureEngine(left_bars=1, right_bars=1)
    highs, lows = engine.find_swing_points(candles)
    
    assert len(lows) == 1
    assert lows[0].price == 6.0
    assert lows[0].index == 2

def test_choch_detection():
    # Downtrend: HH, LL, LH, LL -> then breaks LH (CHoCH)
    candles = [
        make_candle(10, 15, 10, 15, 0), # High 15
        make_candle(15, 15, 5, 5, 1),   # Low 5
        make_candle(5, 12, 5, 12, 2),   # High 12 (LH)
        make_candle(12, 12, 8, 8, 3),   # Low 8 (HL - wait, this is CHoCH!)
        make_candle(8, 14, 8, 14, 4)    # Breaks 12
    ]
    engine = MarketStructureEngine(left_bars=1, right_bars=1)
    res = engine.analyze(candles)
    
    # The engine should detect a CHoCH when price breaks the LH (12)
    event_types = [e.type.value for e in res.events]
    assert "CHoCH" in event_types
