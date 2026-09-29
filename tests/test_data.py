"""Unit tests for Data Layer and DataValidator.
Tests missing candles, duplicate candles, forming candle drop, and OHLC integrity.
"""

import time
import numpy as np
import pandas as pd
import pytest
from src.data.data_validator import DataValidator


def generate_valid_ohlcv(n: int = 300, base_price: float = 100.0) -> pd.DataFrame:
    """Generates synthetic valid OHLCV candles."""
    now_ms = int(time.time() * 1000)
    tf_ms = 15 * 60 * 1000
    start_ts = now_ms - (n * tf_ms)

    timestamps = [start_ts + (i * tf_ms) for i in range(n)]
    opens = [base_price + np.sin(i / 10.0) * 5.0 for i in range(n)]
    highs = [o + abs(np.random.normal(0.5, 0.2)) + 0.1 for o in opens]
    lows = [o - abs(np.random.normal(0.5, 0.2)) - 0.1 for o in opens]
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [1000.0 + (i % 20) * 50.0 for i in range(n)]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_valid_dataset():
    df = generate_valid_ohlcv(250)
    valid, clean_df, err = DataValidator.validate_and_clean_ohlcv(df, min_candles=100)
    assert valid is True
    assert clean_df is not None
    assert err is None
    assert len(clean_df) >= 100


def test_empty_dataframe():
    valid, clean_df, err = DataValidator.validate_and_clean_ohlcv(pd.DataFrame())
    assert valid is False
    assert "Empty" in err


def test_nan_values_rejected():
    df = generate_valid_ohlcv(200)
    df.loc[10, "close"] = np.nan
    valid, _, err = DataValidator.validate_and_clean_ohlcv(df)
    assert valid is False
    assert "NaN" in err


def test_negative_prices_rejected():
    df = generate_valid_ohlcv(200)
    df.loc[15, "low"] = -5.0
    valid, _, err = DataValidator.validate_and_clean_ohlcv(df)
    assert valid is False
    assert "zero or negative" in err


def test_ohlc_inconsistency_rejected():
    df = generate_valid_ohlcv(200)
    # High < Low is invalid
    df.loc[20, "high"] = df.loc[20, "low"] - 1.0
    valid, _, err = DataValidator.validate_and_clean_ohlcv(df)
    assert valid is False
    assert "OHLC consistency" in err


def test_duplicate_candles_rejected_strictly():
    """Requirement: Duplicates MUST NOT be silently dropped; they must invalidate data."""
    df = generate_valid_ohlcv(200)
    # Duplicate timestamp
    df.loc[25, "timestamp"] = df.loc[24, "timestamp"]
    valid, _, err = DataValidator.validate_and_clean_ohlcv(df)
    assert valid is False
    assert "duplicate_candles" in err


def test_missing_candles_gap_rejected():
    """Requirement: Non-continuous timestamps must be flagged as missing_candles."""
    df = generate_valid_ohlcv(200)
    # Create gap by removing 2 candles
    df_with_gap = pd.concat([df.iloc[:50], df.iloc[52:]]).reset_index(drop=True)
    valid, _, err = DataValidator.validate_and_clean_ohlcv(df_with_gap, timeframe="15m", allow_gaps=False)
    assert valid is False
    assert "missing_candles" in err


def test_unclosed_candle_dropped():
    now_ms = int(time.time() * 1000)
    # Create candle starting 1 minute ago (not yet closed on 15m timeframe)
    df = generate_valid_ohlcv(150)
    df.iloc[-1, df.columns.get_loc("timestamp")] = now_ms - (60 * 1000)

    valid, clean_df, _ = DataValidator.validate_and_clean_ohlcv(
        df,
        timeframe="15m",
        min_candles=100,
        drop_forming_candle=True,
        current_time_ms=now_ms,
    )
    assert valid is True
    # The last unclosed candle must have been dropped!
    assert len(clean_df) == 149
