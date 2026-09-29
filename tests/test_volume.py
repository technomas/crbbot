"""Unit tests for Volume Analysis and Acceleration without lookahead."""

import numpy as np
import pandas as pd
import pytest
from src.indicators.volume import analyze_volume, calculate_volume_acceleration


def generate_volume_acceleration_data(n: int = 70) -> pd.DataFrame:
    """Generates data where short volume accelerates relative to long volume."""
    timestamps = [1000000 + i * 900000 for i in range(n)]
    prices = [100.0 + np.sin(i / 5.0) for i in range(n)]
    highs = [p + 0.5 for p in prices]
    lows = [p - 0.5 for p in prices]
    opens = prices
    closes = prices

    volumes = []
    for i in range(n):
        if i < 50:
            volumes.append(1000.0)
        else:
            # Volume expands in recent 20 candles
            volumes.append(2500.0)

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_volume_acceleration_calculation():
    df = generate_volume_acceleration_data()
    accel = calculate_volume_acceleration(df, short_window=10, long_window=50, eval_index=-1)
    # Short volume median (~2500) / Long volume median (~1000) should be > 1.8
    assert accel >= 1.5


def test_analyze_volume_with_acceleration():
    df = generate_volume_acceleration_data()
    vol = analyze_volume(df, median_window=20, eval_index=-1)
    assert vol.volume_acceleration >= 1.5
    assert vol.is_acceleration_confirmed is True
