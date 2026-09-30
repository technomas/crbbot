"""VectorBT and historical backtesting engine with zero look-ahead bias.
Executes the identical StrategyAdapter rules across historical data.
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import BacktestMetrics
from src.backtest.strategy_adapter import StrategyAdapter
from src.backtest.metrics import calculate_performance_metrics
from src.backtest.walk_forward import verify_walk_forward_stability


class VectorBTEngine:
    """Historical backtester executing the exact production strategy logic."""

    @staticmethod
    def run_strategy_backtest(
        df: pd.DataFrame,
        symbol: str = "UNKNOWN",
        timeframe: str = "15m",
        min_candles: Optional[int] = None,
        commission: Optional[float] = None,
        slippage: Optional[float] = None,
    ) -> BacktestMetrics:
        """Executes the strategy across historical closed candles.

        Strict Causal Rule:
        At bar t, entry is evaluated only on bar 0..t.
        Order executes on bar t+1 open with commission & slippage.
        """
        required_candles = min_candles if min_candles is not None else config.backtest.evaluation_candles
        comm = commission if commission is not None else config.backtest.commission_rate
        slip = slippage if slippage is not None else config.backtest.slippage_pct

        n = len(df)
        if n < required_candles:
            return calculate_performance_metrics(
                [],
                total_candles=n,
                min_trades=config.backtest.min_trades,
                min_win_rate=config.backtest.min_win_rate,
            )

        opens = df["open"].to_numpy(dtype=float)
        highs = df["high"].to_numpy(dtype=float)
        lows = df["low"].to_numpy(dtype=float)
        closes = df["close"].to_numpy(dtype=float)

        trades: List[Dict[str, Any]] = []

        in_position = False
        entry_price = 0.0
        stop_loss = 0.0
        tp1 = 0.0
        tp2 = 0.0
        tp3 = 0.0
        risk_dist = 0.0
        entry_bar = 0

        # Iterate through evaluation window
        start_bar = max(50, n - required_candles)

        for t in range(start_bar, n - 1):
            if in_position:
                bar_open = opens[t]
                bar_high = highs[t]
                bar_low = lows[t]

                hit_sl = bar_low <= stop_loss
                hit_tp1 = bar_high >= tp1

                # Intrabar ambiguity resolution: conservative assumption
                if hit_sl and hit_tp1:
                    # If open was closer to SL, assume SL hit first
                    dist_to_sl = abs(bar_open - stop_loss)
                    dist_to_tp = abs(bar_open - tp1)
                    if dist_to_sl <= dist_to_tp:
                        hit_tp1 = False
                    else:
                        hit_sl = False

                if hit_sl:
                    exit_price = stop_loss * (1.0 - slip)
                    pnl_pct = ((exit_price - entry_price) / entry_price) - (2.0 * comm)
                    r_mult = (exit_price - entry_price) / risk_dist if risk_dist > 0 else -1.0
                    trades.append({
                        "entry_bar": entry_bar,
                        "exit_bar": t,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "pnl_pct": pnl_pct,
                        "r_multiple": r_mult,
                        "is_win": False,
                        "bars_held": t - entry_bar,
                        "exit_reason": "STOP_LOSS",
                    })
                    in_position = False
                    continue

                if hit_tp1:
                    exit_price = tp1 * (1.0 - slip)
                    pnl_pct = ((exit_price - entry_price) / entry_price) - (2.0 * comm)
                    r_mult = (exit_price - entry_price) / risk_dist if risk_dist > 0 else 1.5
                    trades.append({
                        "entry_bar": entry_bar,
                        "exit_bar": t,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "pnl_pct": pnl_pct,
                        "r_multiple": r_mult,
                        "is_win": True,
                        "bars_held": t - entry_bar,
                        "exit_reason": "TAKE_PROFIT_1",
                    })
                    in_position = False
                    continue

                # Max holding period: 40 bars (10 hours on 15M)
                if (t - entry_bar) >= 40:
                    exit_price = closes[t] * (1.0 - slip)
                    pnl_pct = ((exit_price - entry_price) / entry_price) - (2.0 * comm)
                    r_mult = (exit_price - entry_price) / risk_dist if risk_dist > 0 else 0.0
                    trades.append({
                        "entry_bar": entry_bar,
                        "exit_bar": t,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "pnl_pct": pnl_pct,
                        "r_multiple": r_mult,
                        "is_win": pnl_pct > 0,
                        "bars_held": t - entry_bar,
                        "exit_reason": "TIME_EXIT",
                    })
                    in_position = False
                    continue

            # Look for entry setup using StrategyAdapter
            if not in_position:
                setup = StrategyAdapter.evaluate_bar(df, symbol=symbol, t=t)
                if setup is not None:
                    # Execute on bar t+1 Open with slippage & commission
                    next_open = opens[t + 1]
                    entry_price = next_open * (1.0 + slip)
                    stop_loss = setup["stop_loss"]
                    risk_dist = max(entry_price - stop_loss, entry_price * 0.005)
                    tp1 = entry_price + (1.5 * risk_dist)
                    tp2 = entry_price + (2.5 * risk_dist)
                    tp3 = entry_price + (4.0 * risk_dist)
                    entry_bar = t + 1
                    in_position = True

        # Calculate metrics
        metrics = calculate_performance_metrics(
            trades=trades,
            total_candles=required_candles,
            min_trades=config.backtest.min_trades,
            min_win_rate=config.backtest.min_win_rate,
            min_profit_factor=config.backtest.min_profit_factor,
        )

        # Walk-forward stability test
        is_stable, wf_reason, _ = verify_walk_forward_stability(trades)
        metrics.is_out_of_sample_passed = is_stable

        return metrics
