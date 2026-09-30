"""Multi-Timeframe (MTF) alignment and conflict resolution tests.
Tests that 4H Bearish trend strictly blocks 15M Long signals.
"""

import time
import numpy as np
import pandas as pd
import pytest
from src.strategy.signal_engine import SignalEngine
from src.models import SignalStatus, TrendDirection


def make_trending_dataframe(n: int = 150, trend: str = "BULLISH", step: float = 0.5) -> pd.DataFrame:
    now_ms = int(time.time() * 1000)
    tf_ms = 15 * 60 * 1000
    start_ts = now_ms - (n * tf_ms)

    timestamps = [start_ts + (i * tf_ms) for i in range(n)]
    prices = [100.0]
    direction = 1.0 if trend == "BULLISH" else -1.0

    for i in range(n - 1):
        prices.append(prices[-1] + (direction * step) + np.sin(i / 5.0) * 0.2)

    opens = prices
    highs = [p + 0.4 for p in prices]
    lows = [p - 0.4 for p in prices]
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [1000.0 + (i % 5) * 100.0 for i in range(n)]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_4h_bearish_blocks_15m_long():
    """Rule: When 4H is Bearish, 15M cannot take a Long position."""
    df_15m = make_trending_dataframe(200, trend="BULLISH")
    df_4h_bearish = make_trending_dataframe(100, trend="BEARISH", step=1.5)
    df_1h_bullish = make_trending_dataframe(120, trend="BULLISH", step=0.3)

    report = SignalEngine.evaluate_symbol(
        symbol="BTC/USDT",
        df_entry=df_15m,
        df_conf=df_1h_bullish,
        df_macro=df_4h_bearish,
        run_backtest=False,
    )

    assert report.status == SignalStatus.REJECTED
    assert "4H Macro trend is strictly BEARISH" in report.decision_reason


def test_4h_bullish_permits_evaluation():
    """Rule: When 4H is Bullish and 1H is aligned, macro gate passes."""
    df_15m = make_trending_dataframe(200, trend="BULLISH")
    df_4h_bullish = make_trending_dataframe(100, trend="BULLISH", step=1.0)
    df_1h_bullish = make_trending_dataframe(120, trend="BULLISH", step=0.5)

    report = SignalEngine.evaluate_symbol(
        symbol="BTC/USDT",
        df_entry=df_15m,
        df_conf=df_1h_bullish,
        df_macro=df_4h_bullish,
        run_backtest=False,
    )

    # Should not be rejected due to macro trend
    assert "4H Macro trend is strictly BEARISH" not in report.decision_reason
    if report.context:
        assert report.context.macro_aligned is True
