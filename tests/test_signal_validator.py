import pytest
from datetime import datetime, timedelta
from src.models import (
    SignalResult, SignalLevel, TradeSetup, 
    MarketStructureResult, MarketTrend, Candle
)
from src.strategy.signal_validator import SignalValidator

def make_candle(close, idx):
    return Candle(
        timestamp=datetime.now() + timedelta(hours=idx),
        open=100, high=close+5, low=close-5, close=close,
        volume=100, quote_volume=1000
    )

def test_validator_rejects_bad_rr():
    validator = SignalValidator()
    
    signal = SignalResult(
        symbol="TESTUSDT",
        level=SignalLevel.CONFIRMED_SETUP,
        score=85.0,
        trade_setup=TradeSetup(
            entry_zone_low=100.0,
            entry_zone_high=101.0,
            stop_loss=99.0,
            tp1=101.5,
            tp2=102.0,
            tp3=102.5,
            risk_reward_ratio=0.8,  # Bad R/R
            atr=1.0
        )
    )
    
    h4_struct = MarketStructureResult(trend=MarketTrend.BULLISH, swing_highs=[], swing_lows=[], events=[])
    m15_candles = [make_candle(100, i) for i in range(50)]
    
    result = validator.validate(signal, h4_struct, m15_candles, signal.trade_setup, 100.0)
    
    assert result.level == SignalLevel.NO_SIGNAL
    assert any("R/R" in r for r in result.risks)

def test_validator_rejects_overextension():
    validator = SignalValidator()
    
    signal = SignalResult(
        symbol="TESTUSDT",
        level=SignalLevel.CONFIRMED_SETUP,
        score=85.0,
        trade_setup=TradeSetup(
            entry_zone_low=120.0,
            entry_zone_high=121.0,
            stop_loss=115.0,
            tp1=125.0,
            tp2=130.0,
            tp3=135.0,
            risk_reward_ratio=2.0,
            atr=2.0
        )
    )
    
    h4_struct = MarketStructureResult(trend=MarketTrend.BULLISH, swing_highs=[], swing_lows=[], events=[])
    
    # Create candles showing 20% pump (overextended)
    m15_candles = [make_candle(100, i) for i in range(40)]
    m15_candles.extend([make_candle(120, i) for i in range(40, 50)])
    
    result = validator.validate(signal, h4_struct, m15_candles, signal.trade_setup, 120.0)
    
    assert result.level == SignalLevel.NO_SIGNAL
    assert any("Overextended" in r or "overextended" in r.lower() for r in result.risks)

def test_validator_accepts_good_signal():
    validator = SignalValidator()
    
    signal = SignalResult(
        symbol="TESTUSDT",
        level=SignalLevel.CONFIRMED_SETUP,
        score=85.0,
        trade_setup=TradeSetup(
            entry_zone_low=100.0,
            entry_zone_high=101.0,
            stop_loss=97.0,
            tp1=105.0,
            tp2=108.0,
            tp3=112.0,
            risk_reward_ratio=1.8,
            atr=1.5
        )
    )
    
    h4_struct = MarketStructureResult(trend=MarketTrend.BULLISH, swing_highs=[], swing_lows=[], events=[])
    m15_candles = [make_candle(100, i) for i in range(50)]
    
    result = validator.validate(signal, h4_struct, m15_candles, signal.trade_setup, 100.0)
    
    assert result.level == SignalLevel.CONFIRMED_SETUP
