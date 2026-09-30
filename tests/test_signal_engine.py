"""Unit tests for the end-to-end SignalEngine."""

import pandas as pd
import pytest
from src.strategy.signal_engine import SignalEngine
from src.models import SignalStatus


def test_reject_when_no_order_block():
    # Flat market with no impulsive displacement
    df = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(50)],
        "open": [100.0] * 50,
        "high": [100.2] * 50,
        "low": [99.8] * 50,
        "close": [100.0] * 50,
        "volume": [1000.0] * 50,
    })

    report = SignalEngine.evaluate_symbol("TEST/USDT", df, run_backtest=False)
    assert report.status == SignalStatus.REJECTED
    assert "No valid Bullish Order Block" in report.decision_reason
    assert report.score.total_score == 0.0


def test_signal_score_is_not_probability():
    """Confirms Signal Score is capped at 100 and clearly distinguished from win rate."""
    df = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(50)],
        "open": [100.0 + i * 0.1 for i in range(50)],
        "high": [100.5 + i * 0.1 for i in range(50)],
        "low": [99.5 + i * 0.1 for i in range(50)],
        "close": [100.2 + i * 0.1 for i in range(50)],
        "volume": [1000.0] * 50,
    })
    report = SignalEngine.evaluate_symbol("TEST/USDT", df, run_backtest=False)
    assert report.score.total_score <= 100.0
    # Win rate is in backtest object, not in score
    assert report.backtest is None or isinstance(report.backtest.win_rate_pct, float)
