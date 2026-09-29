"""Unit tests for Volatility and Range Compression Detector."""

import numpy as np
import pandas as pd
import pytest
from src.strategy.compression import detect_compression


def generate_compression_data(n: int = 50) -> pd.DataFrame:
    """Generates wide volatility earlier, followed by extreme range compression."""
    # First 35 candles: wide volatility (range ~ 3%)
    prices = [100.0]
    for i in range(35):
        prices.append(100.0 + np.sin(i / 2.0) * 3.0)

    # Next 15 candles: tight compression (range ~ 0.3%)
    for i in range(15):
        prices.append(prices[-1] + np.sin(i / 2.0) * 0.2)

    highs = []
    lows = []
    for i, p in enumerate(prices):
        if i < 35:
            highs.append(p + 1.5)
            lows.append(p - 1.5)
        else:
            highs.append(p + 0.15)
            lows.append(p - 0.15)

    timestamps = [1000000 + i * 900000 for i in range(len(prices))]
    opens = prices
    closes = prices
    volumes = [1000.0 for _ in range(len(prices))]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_range_compression_detected():
    df = generate_compression_data()
    comp = detect_compression(df, short_window=10, long_window=30, max_compression_ratio=0.70)
    assert comp.is_compressed is True
    assert comp.compression_ratio < 0.70
    assert comp.score >= 12.0
