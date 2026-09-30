"""Average True Range (ATR) calculation."""

from __future__ import annotations
import numpy as np
import pandas as pd


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculates Wilder's Average True Range.

    TR = max(High - Low, abs(High - Close_prev), abs(Low - Close_prev))
    ATR = RMA(TR, period)
    """
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)

    n = len(df)
    if n == 0:
        return pd.Series(dtype=float)

    tr = np.zeros(n, dtype=float)
    tr[0] = high[0] - low[0]

    for i in range(1, n):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr[i] = max(hl, hc, lc)

    # Wilder's RMA / exponential smoothing
    atr = np.zeros(n, dtype=float)
    if n < period:
        atr[:] = np.nan
        return pd.Series(atr, index=df.index)

    # Initial SMA
    atr[period - 1] = np.mean(tr[:period])
    alpha = 1.0 / period

    for i in range(period, n):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period

    atr[: period - 1] = np.nan
    return pd.Series(atr, index=df.index)
