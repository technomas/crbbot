import pytest
from datetime import datetime, timedelta
from src.models import Candle, MarketStructureResult, MarketTrend
from src.analysis.bottom_detection import BottomDetector

def make_candle(open_, high, low, close, idx):
    return Candle(
        timestamp=datetime.now() + timedelta(hours=idx),
        open=open_, high=high, low=low, close=close, volume=100.0, quote_volume=1000.0
    )

def test_bottom_detector_sweep_and_reclaim():
    # Simulate a sweep: Swing low at 100. Price drops to 95, then closes at 102
    candles = [make_candle(100, 105, 95, 102, i) for i in range(10)]
    candles[8].low = 95  # Sweep
    candles[8].close = 102 # Reclaim
    
    # Mock structure
    from src.models import SwingPoint, SwingType
    mock_structure = MarketStructureResult(
        trend=MarketTrend.BEARISH,
        swing_highs=[],
        swing_lows=[SwingPoint(type=SwingType.LOW, price=100.0, index=5, timestamp=datetime.now())],
        events=[]
    )
    
    detector = BottomDetector()
    result = detector.analyze(candles, mock_structure)
    
    assert result.liquidity_sweep is True
    assert result.reclaim is True
    assert result.score > 0
