"""
Market regime classification using BTC.
"""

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
    """Classify BTC market regime on the 4h timeframe."""
    if df_btc_4h is None or df_btc_4h.empty or len(df_btc_4h) < 50:
        return MarketRegime.UNKNOWN

    df = df_btc_4h.copy()

    if "ema50" not in df.columns:
        df["ema50"] = ema(df["close"], 50)

    last_close = float(df["close"].iloc[-1])
    ema50 = float(df["ema50"].iloc[-1]) if pd.notna(df["ema50"].iloc[-1]) else None

    if ema50 is None:
        return MarketRegime.UNKNOWN

    ret_24h = 0.0
    if len(df) >= 7:
        past_close = float(df["close"].iloc[-7])
        if past_close > 0:
            ret_24h = ((last_close / past_close) - 1.0) * 100.0

    if last_close < ema50 and ret_24h <= -3.0:
        return MarketRegime.STRONG_BEAR

    if last_close < ema50:
        return MarketRegime.BEAR

    if last_close > ema50 and ret_24h >= 3.0:
        return MarketRegime.BULL

    return MarketRegime.NEUTRAL