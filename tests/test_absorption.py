"""Unit tests for Institutional Selling Absorption Detector."""

import numpy as np
import pandas as pd
import pytest
from src.strategy.absorption import detect_selling_absorption


def generate_selling_absorption_data(n: int = 50) -> pd.DataFrame:
    """Generates a scenario where volume surges massively at support while price refuses to drop."""
    timestamps = [1000000 + i * 900000 for i in range(n)]
    prices = [100.0] * n
    highs = []
    lows = []
    opens = []
    closes = []
    volumes = []

    for i in range(n):
        if i < 35:
            highs.append(101.0)
            lows.append(99.0)
            opens.append(100.0)
            closes.append(100.0)
            volumes.append(1000.0)
        else:
            # Volume 2.5x higher, lower wicks dip to 99.2 but close at 100.0 (absorption)
            highs.append(100.2)
            lows.append(99.2)
            opens.append(99.8)
            closes.append(100.0)
            volumes.append(2800.0)

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_selling_absorption_detected():
    df = generate_selling_absorption_data()
    abs_res = detect_selling_absorption(df, window=15)
    assert abs_res.is_absorbed is True
    assert abs_res.volume_surge_ratio >= 1.5
    assert abs_res.price_progress_pct <= 1.5
    assert abs_res.score >= 15.0
