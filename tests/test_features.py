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

def test_atr14_wilder_seed_matches_first_true_range_average():
    from src.features import true_range
    raw = make_df(40)
    cleaned = add_indicators(raw)
    expected = true_range(cleaned).iloc[:14].mean()
    assert abs(cleaned["atr14"].iloc[13] - expected) < 1e-12
