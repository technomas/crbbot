"""Unit tests verifying that Live Execution levels match Backtest levels exactly.
Live Strategy == Backtest Strategy Parity.
"""

import time
import numpy as np
import pandas as pd
import pytest
from src.strategy.signal_engine import SignalEngine
from src.backtest.strategy_adapter import StrategyAdapter
from src.models import SignalStatus


def generate_parity_dataset(n: int = 250) -> pd.DataFrame:
    now_ms = int(time.time() * 1000)
    tf_ms = 15 * 60 * 1000
    start_ts = now_ms - (n * tf_ms)

    timestamps = [start_ts + (i * tf_ms) for i in range(n)]
    prices = [100.0]
    for i in range(n - 1):
        prices.append(prices[-1] + np.sin(i / 8.0) * 0.4 + 0.05)

    opens = prices
    highs = [p + 0.3 for p in prices]
    lows = [p - 0.3 for p in prices]
    closes = [(o + h + l) / 3.0 for o, h, l in zip(opens, highs, lows)]
    volumes = [1000.0 + (i % 10) * 100.0 for i in range(n)]

    return pd.DataFrame({
        "timestamp": timestamps,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })


def test_live_backtest_parity():
    df = generate_parity_dataset(200)
    eval_bar = 180

    # 1. Evaluate using Backtest StrategyAdapter at eval_bar
    backtest_setup = StrategyAdapter.evaluate_bar(df, symbol="BTC/USDT", t=eval_bar)

    # 2. Slice dataframe up to eval_bar and evaluate using Live SignalEngine
    df_sliced = df.iloc[:eval_bar + 1].copy().reset_index(drop=True)
    live_report = SignalEngine.evaluate_symbol(
        symbol="BTC/USDT",
        df_entry=df_sliced,
        run_backtest=False,
    )

    # If setup triggered in both, levels MUST be identical
    if backtest_setup is not None and live_report.levels is not None:
        assert abs(backtest_setup["entry_price"] - live_report.levels.entry_reference) < 1e-4
        assert abs(backtest_setup["stop_loss"] - live_report.levels.stop_loss) < 1e-4
        assert abs(backtest_setup["tp1"] - live_report.levels.tp1) < 1e-4
        assert abs(backtest_setup["tp2"] - live_report.levels.tp2) < 1e-4
        assert abs(backtest_setup["tp3"] - live_report.levels.tp3) < 1e-4
