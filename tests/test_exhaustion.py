"""Unit tests for Downtrend Exhaustion Detector."""

import numpy as np
import pandas as pd
import pytest
from src.strategy.exhaustion import detect_downtrend_exhaustion


def generate_downtrend_with_exhaustion(n: int = 60) -> pd.DataFrame:
    """Generates a dataset where price falls sharply, then decelerates into tight support."""
    prices = [100.0]
    # First 30 candles: sharp downward velocity
    for _ in range(30):
        prices.append(prices[-1] - 0.8 - np.random.uniform(0.0, 0.3))

    # Next 30 candles: deceleration, small ranges, support clustering
    bottom = prices[-1]
    for i in range(30):
        prices.append(bottom + np.sin(i / 3.0) * 0.3 + 0.1)

    timestamps = [1000000 + i * 900000 for i in range(len(prices))]
    highs = [p + 0.4 for p in prices]
    lows = [p - 0.4 for p in prices]
    opens = prices
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [1000.0 + (i % 10) * 50.0 for i in range(len(prices))]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def generate_persistent_aggressive_dump(n: int = 60) -> pd.DataFrame:
    """Generates continuous sharp dump without exhaustion."""
    prices = [100.0]
    for _ in range(n):
        prices.append(prices[-1] - 1.2 - np.random.uniform(0.0, 0.5))

    timestamps = [1000000 + i * 900000 for i in range(len(prices))]
    highs = [p + 0.5 for p in prices]
    lows = [p - 0.5 for p in prices]
    opens = prices
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [2000.0 for _ in range(len(prices))]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_downtrend_exhaustion_detected():
    df = generate_downtrend_with_exhaustion()
    metrics = detect_downtrend_exhaustion(df, lookback_bars=40)
    assert metrics.decline_magnitude_atr >= 2.0
    assert metrics.score >= 10.0


def test_persistent_dump_rejected():
    """An ongoing aggressive dump with expanding ranges must NOT be flagged as exhausted."""
    df = generate_persistent_aggressive_dump()
    metrics = detect_downtrend_exhaustion(df, lookback_bars=40)
    # Momentum decay should be false or high ratio
    assert metrics.momentum_deterioration_ratio > 0.70
