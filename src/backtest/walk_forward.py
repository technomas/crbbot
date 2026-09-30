"""Walk-Forward In-Sample vs Out-of-Sample backtest verification."""

from __future__ import annotations
from typing import Tuple, Dict, Any, List
from src.models import BacktestMetrics


def verify_walk_forward_stability(
    trades: List[Dict[str, Any]],
    split_ratio: float = 0.70,
    min_oos_win_rate: float = 0.50,
) -> Tuple[bool, str, Dict[str, float]]:
    """Splits trades into In-Sample (IS) and Out-Of-Sample (OOS) to ensure robustness."""
    if not trades or len(trades) < 6:
        return True, "Sample size too small for walk-forward split", {}

    split_idx = int(len(trades) * split_ratio)
    is_trades = trades[:split_idx]
    oos_trades = trades[split_idx:]

    if not oos_trades:
        return True, "No OOS trades to evaluate", {}

    is_wins = sum(1 for t in is_trades if t.get("is_win", False))
    oos_wins = sum(1 for t in oos_trades if t.get("is_win", False))

    is_wr = (is_wins / len(is_trades)) * 100.0 if is_trades else 0.0
    oos_wr = (oos_wins / len(oos_trades)) * 100.0 if oos_trades else 0.0

    stats = {
        "is_win_rate": round(is_wr, 2),
        "oos_win_rate": round(oos_wr, 2),
        "is_trades": len(is_trades),
        "oos_trades": len(oos_trades),
    }

    if oos_wr < (min_oos_win_rate * 100.0):
        return False, f"Out-of-sample win rate degraded to {oos_wr:.1f}% (< {min_oos_win_rate * 100:.1f}%)", stats

    return True, "Walk-forward stability confirmed", stats
