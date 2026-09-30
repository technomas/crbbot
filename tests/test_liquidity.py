"""Unit tests for Liquidity sweep and reclaim engine."""

import pandas as pd
import pytest
from src.strategy.liquidity import detect_liquidity_sweep


def create_liquidity_scenario(reclaim: bool = True) -> pd.DataFrame:
    rows = []
    ts = 1700000000000

    # Create swing low at bar 10 with price 95.0
    for i in range(25):
        if i == 10:
            low = 95.0
            open_p = 97.0
            close_p = 96.5
            high = 98.0
        elif i < 10:
            low = 97.0 + (10 - i) * 0.5
            open_p = low + 0.5
            close_p = low + 0.4
            high = low + 1.0
        else:
            low = 97.0 + (i - 10) * 0.4
            open_p = low + 0.5
            close_p = low + 0.6
            high = low + 1.0

        rows.append({
            "timestamp": ts, "open": open_p, "high": high,
            "low": low, "close": close_p, "volume": 1000.0
        })
        ts += 900000

    # Now add the sweep candle at bar 25:
    if reclaim:
        # Wick dips below 95.0 down to 93.5, but closes back above at 96.0!
        rows.append({
            "timestamp": ts, "open": 96.5, "high": 97.0,
            "low": 93.5, "close": 96.0, "volume": 2500.0
        })
    else:
        # Dips below 95.0 and closes down at 93.8 (Breakdown, no reclaim)
        rows.append({
            "timestamp": ts, "open": 95.5, "high": 95.8,
            "low": 93.0, "close": 93.5, "volume": 2500.0
        })

    return pd.DataFrame(rows)


def test_liquidity_sweep_and_reclaim():
    df = create_liquidity_scenario(reclaim=True)
    state = detect_liquidity_sweep(df, pivot_left=3, pivot_right=2)
    assert state.has_sweep is True
    assert state.sweep_low == 93.5
    assert state.reclaim_price == 96.0
    assert state.wick_rejection_ratio >= 0.30
    assert state.liquidity_score > 0


def test_liquidity_breakdown_no_reclaim():
    df = create_liquidity_scenario(reclaim=False)
    state = detect_liquidity_sweep(df, pivot_left=3, pivot_right=2)
    assert state.has_sweep is False
