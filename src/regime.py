"""BTC market-regime classification with elapsed-time-aligned 24h return."""
from __future__ import annotations

from enum import Enum

import pandas as pd

from src.features import ema


class MarketRegime(str, Enum):
    UNKNOWN = "UNKNOWN"
    STRONG_BEAR = "STRONG_BEAR"
    BEAR = "BEAR"
    NEUTRAL = "NEUTRAL"
    BULL = "BULL"


def classify_btc_regime(df_btc_4h: pd.DataFrame) -> MarketRegime:
    """Classify BTC on 4h candles; gaps invalidate the 24h return component."""
    if df_btc_4h is None or df_btc_4h.empty or len(df_btc_4h) < 50:
        return MarketRegime.UNKNOWN
    df = df_btc_4h.copy()
    if "timestamp" in df.columns:
        df = df.sort_values("timestamp").reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    if "ema50" not in df.columns:
        df["ema50"] = ema(df["close"], 50)
    last_close = float(df["close"].iloc[-1])
    ema50_value = df["ema50"].iloc[-1]
    if pd.isna(ema50_value) or last_close <= 0:
        return MarketRegime.UNKNOWN
    ema50 = float(ema50_value)

    ret_24h = None
    if "timestamp" in df.columns:
        timestamps = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
        latest = timestamps.iloc[-1]
        target = latest - pd.Timedelta(hours=24)
        eligible = df.index[timestamps <= target]
        if len(eligible):
            index = eligible[-1]
            past_time = pd.Timestamp(timestamps.loc[index])
            elapsed_hours = (latest - past_time).total_seconds() / 3600.0
            past_close = float(df.loc[index, "close"])
            if abs(elapsed_hours - 24.0) <= 4.0 and past_close > 0:
                ret_24h = (last_close / past_close - 1.0) * 100.0
    elif len(df) >= 7:
        past_close = float(df["close"].iloc[-7])
        if past_close > 0:
            ret_24h = (last_close / past_close - 1.0) * 100.0

    # Without a trustworthy elapsed 24h return, never assert STRONG_BEAR/BULL from
    # a positional row count; the EMA regime can still be classified conservatively.
    if last_close < ema50 and ret_24h is not None and ret_24h <= -3.0:
        return MarketRegime.STRONG_BEAR
    if last_close < ema50:
        return MarketRegime.BEAR
    if last_close > ema50 and ret_24h is not None and ret_24h >= 3.0:
        return MarketRegime.BULL
    return MarketRegime.NEUTRAL
