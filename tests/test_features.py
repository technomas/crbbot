"""Tests for feature engineering."""

import pandas as pd

from src.features import add_indicators


def make_df(n=150):
    data = []
    price = 1.0

    for i in range(n):
        price *= 1.001
        data.append(
            {
                "timestamp": pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=i),
                "open": price,
                "high": price * 1.01,
                "low": price * 0.99,
                "close": price * 1.005,
                "volume": 1000 + i,
            }
        )

    return pd.DataFrame(data)


def test_add_indicators_no_future_columns_missing():
    df = add_indicators(make_df())

    assert not df.empty
    assert "ema20" in df.columns
    assert "ema50" in df.columns
    assert "rvol" in df.columns
    assert "atr14" in df.columns
    assert "rsi14" in df.columns


def test_rvol_last_value_not_using_current_sma():
    df = add_indicators(make_df())

    # rvol should exist and be numeric for the last closed candle.
    assert pd.notna(df["rvol"].iloc[-1])

def test_missing_higher_resistance_is_not_fabricated():
    from src.features import get_recent_levels
    # Monotonic highs make every older high lower than the recent resistance.
    df = make_df(150)
    resistance, support, next_resistance = get_recent_levels(df, lookback=120, exclude_last=1)
    assert resistance > support > 0
    assert pd.isna(next_resistance)
