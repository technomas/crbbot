"""Unit tests for Order Block detection and mitigation."""

import numpy as np
import pandas as pd
import pytest
from src.strategy.order_block import detect_bullish_order_blocks
from src.models import OBStatus


def create_order_block_scenario(break_ob: bool = False, test_ob: bool = False) -> pd.DataFrame:
    """Creates a synthetic OHLCV sequence featuring a classic bullish order block."""
    rows = []
    ts = 1700000000000
    price = 100.0

    # 1. Warm-up consolidation (25 bars)
    for _ in range(25):
        rows.append({
            "timestamp": ts, "open": price, "high": price + 0.5,
            "low": price - 0.5, "close": price + 0.1, "volume": 1000.0
        })
        ts += 900000

    # 2. Origin Bearish Candle (the Order Block)
    ob_idx = len(rows)
    rows.append({
        "timestamp": ts, "open": 100.0, "high": 100.2,
        "low": 98.0, "close": 98.2, "volume": 1100.0
    })
    ts += 900000

    # 3. Impulsive Bullish Displacement (3 candles)
    # Candle 1: massive breakout
    rows.append({
        "timestamp": ts, "open": 98.5, "high": 102.5,
        "low": 98.4, "close": 102.0, "volume": 3500.0  # High volume!
    })
    ts += 900000
    rows.append({
        "timestamp": ts, "open": 102.0, "high": 104.0,
        "low": 101.8, "close": 103.5, "volume": 2800.0
    })
    ts += 900000

    # 4. Subsequent candles
    if break_ob:
        # Candle penetrates and closes below OB Low (98.0)
        rows.append({
            "timestamp": ts, "open": 101.0, "high": 101.2,
            "low": 96.0, "close": 97.0, "volume": 2000.0
        })
    elif test_ob:
        # Wick dips to 98.5 (inside [98.0, 100.2]), but close bounces to 101.0
        rows.append({
            "timestamp": ts, "open": 102.0, "high": 102.5,
            "low": 98.5, "close": 101.0, "volume": 1500.0
        })
    else:
        # Price remains higher
        rows.append({
            "timestamp": ts, "open": 103.5, "high": 105.0,
            "low": 103.0, "close": 104.5, "volume": 1200.0
        })

    return pd.DataFrame(rows)


def test_valid_bullish_order_block():
    df = create_order_block_scenario(break_ob=False, test_ob=False)
    obs = detect_bullish_order_blocks(df, min_displacement_atr=1.0, min_volume_ratio=1.2)
    assert len(obs) >= 1
    best_ob = obs[-1]
    assert best_ob.ob_low == 98.0
    assert best_ob.ob_high == 100.2
    assert best_ob.ob_status == OBStatus.UNMITIGATED
    assert best_ob.is_valid is True


def test_broken_order_block_invalidated():
    df = create_order_block_scenario(break_ob=True)
    obs = detect_bullish_order_blocks(df, min_displacement_atr=1.0, min_volume_ratio=1.2)
    # The broken OB must not be returned as an active valid OB
    matching = [ob for ob in obs if ob.ob_low == 98.0]
    assert len(matching) == 0


def test_tested_order_block_status():
    df = create_order_block_scenario(test_ob=True)
    obs = detect_bullish_order_blocks(df, min_displacement_atr=1.0, min_volume_ratio=1.2)
    assert len(obs) >= 1
    best_ob = obs[-1]
    assert best_ob.ob_status == OBStatus.TESTED
