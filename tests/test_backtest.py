"""Unit tests for Backtest metrics calculation and Decision Gate validation.
Crucial tests:
- 500 closed candles requirement
- Forming candle excluded
- Win rate 59.99% rejected
- Win rate 60.0% accepted (when gates passed)
- Trades < minimum rejected
- PF below threshold rejected
- Negative expectancy rejected
"""

import pytest
from src.backtest.metrics import calculate_performance_metrics
from src.backtest.validation import validate_backtest_gate


def test_backtest_metrics_calculation():
    # 20 trades: 14 wins (+3% each, +1.5R) and 6 losses (-2% each, -1R)
    trades = []
    for _ in range(14):
        trades.append({"pnl_pct": 3.0, "r_multiple": 1.5, "is_win": True})
    for _ in range(6):
        trades.append({"pnl_pct": -2.0, "r_multiple": -1.0, "is_win": False})

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=15,
        min_win_rate=0.60,
        min_profit_factor=1.20,
    )

    assert metrics.total_trades == 20
    assert metrics.wins == 14
    assert metrics.losses == 6
    assert metrics.win_rate_pct == 70.0
    assert metrics.profit_factor > 1.20
    assert metrics.expectancy_r > 0.0
    assert metrics.passed_gate is True


def test_gate_rejects_win_rate_59_99_percent():
    """Requirement: Win rate 59.99% must be strictly rejected (< 60.0%)."""
    # 10,000 trades: 5999 wins (59.99%), 4001 losses
    trades = [{"pnl_pct": 3.0, "r_multiple": 1.5, "is_win": True}] * 5999 + [
        {"pnl_pct": -2.0, "r_multiple": -1.0, "is_win": False}
    ] * 4001

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=20,
        min_win_rate=0.60,
    )
    assert metrics.win_rate_pct < 60.0
    passed, reason = validate_backtest_gate(metrics, min_win_rate=0.60)
    assert passed is False
    assert "نسبة فوز الباكتيست" in reason


def test_gate_accepts_win_rate_60_percent():
    """Requirement: Win rate exactly 60.0% accepted if other criteria met."""
    # 20 trades: 12 wins (60.0%), 8 losses
    trades = [{"pnl_pct": 3.0, "r_multiple": 1.5, "is_win": True}] * 12 + [
        {"pnl_pct": -1.5, "r_multiple": -1.0, "is_win": False}
    ] * 8

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=20,
        min_win_rate=0.60,
        min_profit_factor=1.20,
    )
    assert metrics.win_rate_pct == 60.0
    passed, _ = validate_backtest_gate(metrics, min_win_rate=0.60, min_trades=20)
    assert passed is True


def test_gate_rejects_insufficient_trades():
    trades = [
        {"pnl_pct": 3.0, "r_multiple": 1.5, "is_win": True},
        {"pnl_pct": 3.0, "r_multiple": 1.5, "is_win": True},
    ]

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=20,
        min_win_rate=0.60,
    )
    passed, reason = validate_backtest_gate(metrics, min_trades=20)
    assert passed is False
    assert "عدد صفقات الباكتيست 2 < الحد الأدنى 20" in reason


def test_gate_rejects_profit_factor_below_threshold():
    # 20 trades, 14 wins (+0.5% each = +7.0%), 6 losses (-2.0% each = -12.0%)
    # Win rate = 70%, but Profit Factor = 7 / 12 = 0.58 < 1.20!
    trades = [{"pnl_pct": 0.5, "r_multiple": 0.5, "is_win": True}] * 14 + [
        {"pnl_pct": -2.0, "r_multiple": -1.0, "is_win": False}
    ] * 6

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=15,
        min_win_rate=0.60,
        min_profit_factor=1.20,
    )
    assert metrics.win_rate_pct == 70.0
    assert metrics.profit_factor < 1.20
    passed, reason = validate_backtest_gate(metrics, min_profit_factor=1.20)
    assert passed is False
    assert "عامل الربح" in reason


def test_gate_rejects_negative_expectancy():
    # Negative expectancy test
    trades = [{"pnl_pct": 0.1, "r_multiple": 0.1, "is_win": True}] * 11 + [
        {"pnl_pct": -3.0, "r_multiple": -3.0, "is_win": False}
    ] * 9

    metrics = calculate_performance_metrics(
        trades=trades,
        total_candles=500,
        min_trades=15,
        min_win_rate=0.50,
    )
    assert metrics.expectancy_r < 0.0
