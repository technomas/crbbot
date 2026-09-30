"""Decision Gate backtest validator."""

from __future__ import annotations
from typing import Tuple, Optional
from src.models import BacktestMetrics
from src.config import config


def validate_backtest_gate(
    metrics: Optional[BacktestMetrics],
    min_win_rate: Optional[float] = None,
    min_trades: Optional[int] = None,
    min_profit_factor: Optional[float] = None,
) -> Tuple[bool, str]:
    """Strict Decision Gate verifying historical statistical significance.

    Returns:
        (passed, reason)
    """
    if metrics is None:
        return False, "Backtest metrics unavailable or execution failed"

    req_wr = (min_win_rate if min_win_rate is not None else config.backtest.min_win_rate) * 100.0
    req_trades = min_trades if min_trades is not None else config.backtest.min_trades
    req_pf = min_profit_factor if min_profit_factor is not None else config.backtest.min_profit_factor

    if metrics.total_trades < req_trades:
        return False, f"إشارة ضعيفة - تم تجاهلها (عدد صفقات الباكتيست {metrics.total_trades} < الحد الأدنى {req_trades})"

    if metrics.win_rate_pct < req_wr:
        return False, f"إشارة ضعيفة - تم تجاهلها (نسبة فوز الباكتيست {metrics.win_rate_pct:.1f}% < المطلوبة {req_wr:.1f}%)"

    if metrics.profit_factor < req_pf:
        return False, f"إشارة ضعيفة - تم تجاهلها (عامل الربح {metrics.profit_factor:.2f} < المطلوب {req_pf:.2f})"

    return True, "Backtest gate passed successfully"
