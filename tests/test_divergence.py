"""Unit tests for RSI Bullish Divergence detection and look-ahead prevention."""

import numpy as np
import pandas as pd
import pytest
from src.indicators.divergence import detect_bullish_rsi_divergence
from src.indicators.rsi import calculate_rsi


def create_divergence_data(has_bullish_div: bool = True) -> pd.DataFrame:
    """Builds a sequence with two clear swing lows."""
    n = 100
    prices = [100.0] * n

    # First trough around bar 30 (Price 90.0)
    for i in range(20, 40):
        dist = abs(i - 30)
        prices[i] = 90.0 + dist * 1.0

    # Intermediate bounce to 102.0 around bar 50
    for i in range(40, 60):
        dist = abs(i - 50)
        prices[i] = 102.0 - dist * 0.6

    # Second trough around bar 70
    # If has_bullish_div: Price lower low (86.0), but drops much slower so RSI stays higher
    if has_bullish_div:
        for i in range(60, 80):
            dist = abs(i - 70)
            prices[i] = 86.0 + dist * 0.8
    else:
        # Sharp crash to 80.0 causing RSI to crash lower as well
        for i in range(60, 80):
            dist = abs(i - 70)
            prices[i] = 80.0 + dist * 0.5

    # Recovery after bar 80 to 95.0
    for i in range(80, n):
        prices[i] = 90.0 + (i - 80) * 0.5

    timestamps = [1700000000000 + i * 900000 for i in range(n)]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": prices,
        "high": [p + 0.5 for p in prices],
        "low": [p - 0.5 for p in prices],
        "close": prices,
        "volume": [1000.0] * n,
    })


def test_rsi_divergence_future_leakage_prevented():
    """Verifies that at the exact bar where Pivot 2 low occurs, divergence is NOT yet declared

    because confirmation requires right bars to close.
    """
    df = create_divergence_data(has_bullish_div=True)

    # At bar 70 (where low 2 occurs), pivot_right=3 means it cannot be known until bar 73
    div_at_70 = detect_bullish_rsi_divergence(df, pivot_left=4, pivot_right=3, eval_index=70)
    assert div_at_70.has_divergence is False

    # At bar 71, still not confirmed
    div_at_71 = detect_bullish_rsi_divergence(df, pivot_left=4, pivot_right=3, eval_index=71)
    assert div_at_71.has_divergence is False


def test_rsi_divergence_insufficient_pivot_distance():
    """If pivots are too close, it should reject divergence."""
    df = create_divergence_data(has_bullish_div=True)
    # Require min_pivot_distance = 60 (which is larger than our ~40 bar distance)
    div = detect_bullish_rsi_divergence(df, min_pivot_distance=60, eval_index=76)
    assert div.has_divergence is False
