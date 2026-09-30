"""Unit tests for Pre-Breakout / Fast Explosion Setup Engine."""

import numpy as np
import pandas as pd
import pytest
from src.strategy.pre_breakout import evaluate_pre_breakout
from src.models import SignalStatus


def generate_ideal_pre_breakout_data(n: int = 100) -> pd.DataFrame:
    """Generates an ideal pre-breakout accumulation base."""
    # 1. Prior downtrend (bars 0 - 50)
    prices = [100.0]
    for _ in range(50):
        prices.append(prices[-1] - 0.5)

    # 2. Base formation with compression and absorption (bars 51 - 100)
    bottom = prices[-1]
    for i in range(50):
        prices.append(bottom + np.sin(i / 4.0) * 0.2)

    highs = []
    lows = []
    opens = prices
    closes = prices
    volumes = []

    for i, p in enumerate(prices):
        if i < 50:
            highs.append(p + 0.6)
            lows.append(p - 0.6)
            volumes.append(1000.0)
        else:
            # Compressed ranges and rising volume
            highs.append(p + 0.15)
            lows.append(p - 0.25)  # slight lower wicks
            volumes.append(1500.0 + (i - 50) * 20.0)

    timestamps = [1000000 + i * 900000 for i in range(len(prices))]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_pre_breakout_evaluation():
    df = generate_ideal_pre_breakout_data()
    setup = evaluate_pre_breakout(df, symbol="TEST/USDT")
    assert setup.status == SignalStatus.PRE_BREAKOUT_WATCH
    assert setup.accumulation_evidence_score >= 50.0
    assert setup.volume_acceleration >= 1.0
