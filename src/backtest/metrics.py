"""Calculates comprehensive trading performance and risk-adjusted metrics."""

from __future__ import annotations
from typing import List, Dict, Any
import numpy as np
from src.models import BacktestMetrics


def calculate_performance_metrics(
    trades: List[Dict[str, Any]],
    total_candles: int,
    min_trades: int = 15,
    min_win_rate: float = 0.60,
    min_profit_factor: float = 1.20,
    max_drawdown: float = 0.25,
) -> BacktestMetrics:
    """Computes institutional backtest performance metrics.

    Args:
        trades: List of trade dicts containing 'pnl_pct', 'r_multiple', 'is_win'
        total_candles: Total historical candles tested
    """
    total_count = len(trades)

    if total_count == 0:
        return BacktestMetrics(
            candles_evaluated=total_candles,
            total_trades=0,
            wins=0,
            losses=0,
            win_rate_pct=0.0,
            loss_rate_pct=0.0,
            profit_factor=0.0,
            expectancy_r=0.0,
            average_win_pct=0.0,
            average_loss_pct=0.0,
            max_drawdown_pct=0.0,
            consecutive_losses=0,
            consecutive_wins=0,
            passed_gate=False,
            rejection_reason="No trades generated during historical backtest",
        )

    wins = [t for t in trades if t["is_win"]]
    losses = [t for t in trades if not t["is_win"]]

    win_count = len(wins)
    loss_count = len(losses)

    win_rate = (win_count / total_count) * 100.0
    loss_rate = (loss_count / total_count) * 100.0

    gross_profit = sum(t["pnl_pct"] for t in wins)
    gross_loss = abs(sum(t["pnl_pct"] for t in losses))

    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    else:
        profit_factor = 99.0 if gross_profit > 0 else 0.0

    avg_win_pct = (gross_profit / win_count) if win_count > 0 else 0.0
    avg_loss_pct = (gross_loss / loss_count) if loss_count > 0 else 0.0

    # R-Multiples and Expectancy
    r_multiples = [t.get("r_multiple", 0.0) for t in trades]
    expectancy_r = float(np.mean(r_multiples)) if r_multiples else 0.0

    # Drawdown calculation on cumulative equity curve
    cumulative = np.cumsum([t["pnl_pct"] for t in trades])
    peak = np.maximum.accumulate(cumulative)
    drawdowns = peak - cumulative
    max_dd = float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0

    # Consecutive streaks
    max_cons_wins = 0
    max_cons_losses = 0
    curr_wins = 0
    curr_losses = 0

    for t in trades:
        if t["is_win"]:
            curr_wins += 1
            curr_losses = 0
            if curr_wins > max_cons_wins:
                max_cons_wins = curr_wins
        else:
            curr_losses += 1
            curr_wins = 0
            if curr_losses > max_cons_losses:
                max_cons_losses = curr_losses

    # Decision Gate evaluation
    passed_gate = True
    rejection_reasons: List[str] = []

    if total_count < min_trades:
        passed_gate = False
        rejection_reasons.append(
            f"Backtest sample too small: {total_count} trades < required {min_trades}"
        )

    if (win_rate / 100.0) < min_win_rate:
        passed_gate = False
        rejection_reasons.append(
            f"Backtest Win Rate {win_rate:.1f}% < required {min_win_rate * 100:.1f}%"
        )

    if profit_factor < min_profit_factor:
        passed_gate = False
        rejection_reasons.append(
            f"Profit Factor {profit_factor:.2f} < required {min_profit_factor:.2f}"
        )

    if (max_dd / 100.0) > max_drawdown:
        passed_gate = False
        rejection_reasons.append(
            f"Max Drawdown {max_dd:.1f}% > allowed {max_drawdown * 100:.1f}%"
        )

    rejection_msg = " | ".join(rejection_reasons) if rejection_reasons else None

    return BacktestMetrics(
        candles_evaluated=total_candles,
        total_trades=total_count,
        wins=win_count,
        losses=loss_count,
        win_rate_pct=round(win_rate, 2),
        loss_rate_pct=round(loss_rate, 2),
        profit_factor=round(profit_factor, 2),
        expectancy_r=round(expectancy_r, 2),
        average_win_pct=round(avg_win_pct, 2),
        average_loss_pct=round(avg_loss_pct, 2),
        max_drawdown_pct=round(max_dd, 2),
        consecutive_losses=max_cons_losses,
        consecutive_wins=max_cons_wins,
        passed_gate=passed_gate,
        rejection_reason=rejection_msg,
    )
