"""Unit tests for Bullish Confirmation level and Breakout verification."""

import pandas as pd
import pytest
from src.strategy.confirmation import (
    calculate_bullish_confirmation_level,
    check_bullish_confirmation,
)
from src.models import OrderBlock, OBStatus, OBType


def test_bullish_confirmation_breakout():
    # Setup df with close above confirmation level and strong volume
    n = 21
    opens = [100.0] * 20 + [105.0]
    highs = [102.0] * 20 + [106.0]
    lows = [99.0] * 20 + [104.5]
    closes = [101.0] * 20 + [105.8]
    volumes = [1000.0] * 20 + [2500.0]

    df = pd.DataFrame({
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })

    conf_level = 104.0
    is_conf, c_close, vol_ratio = check_bullish_confirmation(
        df, confirmation_level=conf_level, min_volume_ratio=1.5
    )
    assert is_conf is True
    assert c_close == 105.8
    assert vol_ratio >= 1.5


def test_false_breakout_wick_only():
    """Wick went above confirmation (106.0 > 104.0), but candle closed back below (103.5 < 104.0).

    Strict rule: Wicks do not count as confirmation!
    """
    df = pd.DataFrame({
        "open": [101.0],
        "high": [106.0],
        "low": [100.5],
        "close": [103.5],  # Closed below 104.0!
        "volume": [3000.0],
    })

    conf_level = 104.0
    is_conf, c_close, _ = check_bullish_confirmation(
        df, confirmation_level=conf_level, min_volume_ratio=1.2
    )
    assert is_conf is False


def test_breakout_rejected_on_weak_volume():
    """Closed above confirmation level, but volume is weak (< 1.5x)."""
    df = pd.DataFrame({
        "open": [101.0] * 20 + [104.0],
        "high": [102.0] * 20 + [106.0],
        "low": [100.0] * 20 + [103.5],
        "close": [101.5] * 20 + [105.5],  # Broke above 104.0
        "volume": [1000.0] * 20 + [900.0],  # Weak volume 0.9x
    })

    conf_level = 104.0
    is_conf, _, vol_ratio = check_bullish_confirmation(
        df, confirmation_level=conf_level, min_volume_ratio=1.5
    )
    assert is_conf is False
    assert vol_ratio < 1.5
