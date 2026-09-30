"""Systematic Anti-Lookahead validation test.
Tests that evaluating signal at bar T produces the EXACT SAME result
even when future candles (T+1, T+2, ...) are appended to the dataset.
"""

import time
import numpy as np
import pandas as pd
import pytest
from src.strategy.signal_engine import SignalEngine
from src.strategy.order_block import detect_bullish_order_blocks
from src.indicators.structure import find_pivots_strictly_causal
from src.indicators.volume import analyze_volume


def generate_scenario_candles(n: int = 200, seed: int = 42) -> pd.DataFrame:
    np.random.seed(seed)
    start_ts = 1700000000000
    tf_ms = 15 * 60 * 1000

    timestamps = [start_ts + (i * tf_ms) for i in range(n)]
    prices = [100.0]
    for _ in range(n - 1):
        ret = np.random.normal(0.0005, 0.008)
        prices.append(prices[-1] * (1.0 + ret))

    opens = prices
    highs = [p * (1.0 + abs(np.random.normal(0.002, 0.001))) for p in prices]
    lows = [p * (1.0 - abs(np.random.normal(0.002, 0.001))) for p in prices]
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [1000.0 + np.random.exponential(500.0) for _ in range(n)]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_no_lookahead_pivots():
    """Confirms that pivots confirmed up to bar T are unchanged after appending future candles."""
    df_full = generate_scenario_candles(200, seed=101)
    df_past = df_full.iloc[:150].copy().reset_index(drop=True)
    df_extended = df_full.copy()  # 50 extra future candles

    p_highs_past, p_lows_past = find_pivots_strictly_causal(df_past, left=5, right=3, max_eval_index=140)
    p_highs_ext, p_lows_ext = find_pivots_strictly_causal(df_extended, left=5, right=3, max_eval_index=140)

    assert len(p_highs_past) == len(p_highs_ext)
    assert len(p_lows_past) == len(p_lows_ext)
    for p1, p2 in zip(p_highs_past, p_highs_ext):
        assert p1.index == p2.index
        assert p1.price == p2.price
        assert p1.confirmed_at_index == p2.confirmed_at_index


def test_no_lookahead_order_blocks():
    """Order blocks detected at evaluation index T must be identical regardless of future candles."""
    df_full = generate_scenario_candles(220, seed=202)
    df_past = df_full.iloc[:150].copy().reset_index(drop=True)
    df_future = df_full.copy()

    obs_past = detect_bullish_order_blocks(df_past, eval_index=140)
    obs_future = detect_bullish_order_blocks(df_future, eval_index=140)

    assert len(obs_past) == len(obs_future)
    for o1, o2 in zip(obs_past, obs_future):
        assert o1.index == o2.index
        assert o1.ob_high == o2.ob_high
        assert o1.ob_low == o2.ob_low
        assert o1.ob_status == o2.ob_status


def test_volume_shifted_baseline_no_future_leakage():
    """Volume ratio at T must not change if future volume spikes occur."""
    df_past = generate_scenario_candles(100, seed=303)
    vol_past = analyze_volume(df_past, eval_index=80)

    df_future = df_past.copy()
    # Add a massive volume spike in the future at bar 95
    df_future.loc[95, "volume"] = 99999999.0
    vol_future = analyze_volume(df_future, eval_index=80)

    assert vol_past.volume_ratio == vol_future.volume_ratio
    assert vol_past.baseline_volume == vol_future.baseline_volume
