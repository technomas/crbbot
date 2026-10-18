"""
Feature engineering.

All features are calculated from closed candles only.
"""

from __future__ import annotations

from typing import Any, Dict

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential moving average."""
    return series.ewm(span=period, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    """True range."""
    prev_close = df["close"].shift(1)
    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - prev_close).abs()
    tr3 = (df["low"] - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Relative Strength Index."""
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.rolling(window=period).mean()
    avg_loss = loss.rolling(window=period).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # No losses but positive gains means RSI=100; no gains or losses means neutral 50.
    out = out.where(~((avg_loss == 0) & (avg_gain > 0)), 100.0)
    out = out.where(~((avg_gain == 0) & (avg_loss > 0)), 0.0)
    out = out.where(~((avg_gain == 0) & (avg_loss == 0)), 50.0)
    return out.fillna(50.0)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add base indicators to a closed OHLCV dataframe."""
    if df is None or df.empty:
        return pd.DataFrame()

    df = df.copy()

    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    required = ["open", "high", "low", "close", "volume"]
    df = df.dropna(subset=required).copy()
    df = df[(df["open"] > 0) & (df["high"] > 0) & (df["low"] > 0) & (df["close"] > 0) & (df["volume"] >= 0)]
    df = df[(df["high"] >= df[["open", "low", "close"]].max(axis=1)) & (df["low"] <= df[["open", "high", "close"]].min(axis=1))]
    df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)

    df["ema20"] = ema(df["close"], 20)
    df["ema50"] = ema(df["close"], 50)

    # Volume average should not include the current candle.
    df["vol_sma20_prev"] = df["volume"].rolling(20).mean().shift(1)
    df["rvol"] = df["volume"] / df["vol_sma20_prev"]

    tr = true_range(df)
    df["atr14"] = tr.rolling(14).mean()
    df["atr_pct"] = df["atr14"] / df["close"] * 100.0
    df["rsi14"] = rsi(df["close"], 14)

    return df


def compute_structure_flags(
    df: pd.DataFrame,
    recent: int = 20,
    prior: int = 40,
) -> tuple[bool, bool, bool, bool, bool]:
    """
    Compute simple structure flags:
    - higher_low
    - higher_high
    - range_contraction
    - atr_contraction
    - volume_dry_up
    """
    if len(df) < recent + prior:
        return False, False, False, False, False

    recent_df = df.iloc[-recent:]
    prior_df = df.iloc[-(recent + prior):-recent]

    recent_low = float(recent_df["low"].min())
    prior_low = float(prior_df["low"].min())
    recent_high = float(recent_df["high"].max())
    prior_high = float(prior_df["high"].max())

    higher_low = recent_low > prior_low * 1.001 if prior_low > 0 else False
    higher_high = recent_high > prior_high * 1.001 if prior_high > 0 else False

    recent_min_low = float(recent_df["low"].min())
    prior_min_low = float(prior_df["low"].min())

    range_recent = (
        ((recent_df["high"].max() - recent_df["low"].min()) / recent_min_low) * 100.0
        if recent_min_low > 0
        else 999.0
    )
    range_prior = (
        ((prior_df["high"].max() - prior_df["low"].min()) / prior_min_low) * 100.0
        if prior_min_low > 0
        else 999.0
    )

    range_contraction = range_recent < range_prior * 0.85 if range_prior < 999.0 else False

    tr = true_range(df)
    atr10 = tr.rolling(10).mean().iloc[-1]
    atr30 = tr.rolling(30).mean().iloc[-1]

    atr_contraction = (
        bool(atr10 < atr30 * 0.90)
        if pd.notna(atr10) and pd.notna(atr30) and atr30 > 0
        else False
    )

    vol_recent = recent_df["volume"].mean()
    vol_prior = prior_df["volume"].mean()

    volume_dry_up = (
        bool(vol_recent < vol_prior * 0.90)
        if pd.notna(vol_recent) and pd.notna(vol_prior) and vol_prior > 0
        else False
    )

    return (
        bool(higher_low),
        bool(higher_high),
        bool(range_contraction),
        bool(atr_contraction),
        bool(volume_dry_up),
    )


def get_recent_levels(
    df: pd.DataFrame,
    lookback: int = 120,
    exclude_last: int = 1,
) -> tuple[float, float, float]:
    """
    Get recent resistance, support, and next resistance.

    The last closed candle is excluded from level calculation to avoid
    using the same candle that confirms the breakout as the source of the level.
    """
    if df is None or df.empty:
        return np.nan, np.nan, np.nan

    hist = df.iloc[:-exclude_last] if exclude_last > 0 and len(df) > exclude_last else df

    if hist.empty:
        return np.nan, np.nan, np.nan

    window = hist.iloc[-lookback:] if len(hist) >= lookback else hist

    resistance = float(window["high"].max())
    support = float(window["low"].min())

    older = hist.iloc[:-lookback] if len(hist) > lookback else pd.DataFrame()
    next_resistance = np.nan

    if not older.empty:
        older_window = older.iloc[-lookback:] if len(older) >= lookback else older
        next_resistance = float(older_window["high"].max())

    if pd.isna(next_resistance) or next_resistance <= resistance:
        base_range = max(resistance - support, resistance * 0.10)
        next_resistance = resistance + base_range

    return resistance, support, next_resistance


def relative_strength(
    df_coin: pd.DataFrame,
    df_btc: pd.DataFrame,
    periods: int = 72,
) -> float:
    """Coin return minus BTC return using matching candle timestamps where available."""
    if df_coin is None or df_btc is None or df_coin.empty or df_btc.empty:
        return 0.0
    coin = df_coin[["timestamp", "close"]].copy() if "timestamp" in df_coin else df_coin[["close"]].copy()
    btc = df_btc[["timestamp", "close"]].copy() if "timestamp" in df_btc else df_btc[["close"]].copy()
    if "timestamp" in coin.columns and "timestamp" in btc.columns:
        joined = coin.merge(btc, on="timestamp", how="inner", suffixes=("_coin", "_btc")).dropna()
        if len(joined) <= periods:
            return 0.0
        c0, c1 = float(joined["close_coin"].iloc[-periods-1]), float(joined["close_coin"].iloc[-1])
        b0, b1 = float(joined["close_btc"].iloc[-periods-1]), float(joined["close_btc"].iloc[-1])
    else:
        if len(coin) <= periods or len(btc) <= periods:
            return 0.0
        c0, c1 = float(coin["close"].iloc[-periods-1]), float(coin["close"].iloc[-1])
        b0, b1 = float(btc["close"].iloc[-periods-1]), float(btc["close"].iloc[-1])
    if min(c0, c1, b0, b1) <= 0:
        return 0.0
    return ((c1 / c0 - 1.0) - (b1 / b0 - 1.0)) * 100.0

def build_feature_snapshot(
    df_1h: pd.DataFrame,
    df_4h: pd.DataFrame,
    df_btc_1h: pd.DataFrame,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Build one feature snapshot from closed candles."""
    strat = settings["strategy"]
    min_bars = int(strat.get("min_bars", 80))

    if df_1h is None or df_4h is None or df_1h.empty or df_4h.empty:
        return {"valid": False}

    if len(df_1h) < min_bars or len(df_4h) < 50:
        return {"valid": False}

    last_1h = df_1h.iloc[-1]
    last_4h = df_4h.iloc[-1]

    close = float(last_1h["close"])
    if close <= 0:
        return {"valid": False}

    resistance, support, next_resistance = get_recent_levels(
        df_1h,
        lookback=int(strat.get("resistance_lookback", 120)),
        exclude_last=1,
    )

    if pd.isna(resistance) or pd.isna(support):
        return {"valid": False}

    atr = float(last_1h["atr14"]) if pd.notna(last_1h["atr14"]) else close * 0.01
    atr_pct = float(last_1h["atr_pct"]) if pd.notna(last_1h["atr_pct"]) else 1.0
    rvol = float(last_1h["rvol"]) if pd.notna(last_1h["rvol"]) else 0.0
    rsi_14 = float(last_1h["rsi14"]) if pd.notna(last_1h["rsi14"]) else 50.0

    (
        higher_low,
        higher_high,
        range_contraction,
        atr_contraction,
        volume_dry_up,
    ) = compute_structure_flags(df_1h)

    close_above_ema20 = bool(close > last_1h["ema20"]) if pd.notna(last_1h["ema20"]) else False
    close_above_ema50 = bool(close > last_1h["ema50"]) if pd.notna(last_1h["ema50"]) else False

    uptrend_1h = (
        bool(close_above_ema20 and last_1h["ema20"] > last_1h["ema50"])
        if pd.notna(last_1h["ema20"]) and pd.notna(last_1h["ema50"])
        else False
    )

    downtrend_1h = (
        bool(close < last_1h["ema20"] and last_1h["ema20"] < last_1h["ema50"])
        if pd.notna(last_1h["ema20"]) and pd.notna(last_1h["ema50"])
        else False
    )

    close_4h = float(last_4h["close"])

    close_above_ema20_4h = (
        bool(close_4h > last_4h["ema20"]) if pd.notna(last_4h["ema20"]) else False
    )
    close_above_ema50_4h = (
        bool(close_4h > last_4h["ema50"]) if pd.notna(last_4h["ema50"]) else False
    )

    uptrend_4h = (
        bool(close_above_ema20_4h and last_4h["ema20"] > last_4h["ema50"])
        if pd.notna(last_4h["ema20"]) and pd.notna(last_4h["ema50"])
        else False
    )

    downtrend_4h = (
        bool(close_4h < last_4h["ema20"] and last_4h["ema20"] < last_4h["ema50"])
        if pd.notna(last_4h["ema20"]) and pd.notna(last_4h["ema50"])
        else False
    )

    distance_from_breakout_pct = (
        ((close - resistance) / resistance) * 100.0
        if close > resistance and resistance > 0
        else 0.0
    )

    distance_from_breakout_atr = (
        ((close - resistance) / atr)
        if close > resistance and atr > 0
        else 0.0
    )

    runup_from_support_pct = (
        ((close - support) / support) * 100.0
        if support > 0
        else 0.0
    )

    headroom_pct = (
        ((next_resistance - close) / close) * 100.0
        if next_resistance > close
        else 0.0
    )

    low_1h = float(last_1h["low"])
    candle_range_pct = (
        ((float(last_1h["high"]) - low_1h) / low_1h) * 100.0
        if low_1h > 0
        else 0.0
    )

    rs_72h = relative_strength(df_1h, df_btc_1h, periods=72)

    return {
        "valid": True,
        "close": close,
        "resistance": resistance,
        "support": support,
        "next_resistance": next_resistance,
        "atr": atr,
        "atr_pct": atr_pct,
        "rvol": rvol,
        "rsi14": rsi_14,
        "higher_low": higher_low,
        "higher_high": higher_high,
        "range_contraction": range_contraction,
        "atr_contraction": atr_contraction,
        "volume_dry_up": volume_dry_up,
        "close_above_ema20": close_above_ema20,
        "close_above_ema50": close_above_ema50,
        "uptrend_1h": uptrend_1h,
        "downtrend_1h": downtrend_1h,
        "close_above_ema20_4h": close_above_ema20_4h,
        "close_above_ema50_4h": close_above_ema50_4h,
        "uptrend_4h": uptrend_4h,
        "downtrend_4h": downtrend_4h,
        "distance_from_breakout_pct": distance_from_breakout_pct,
        "distance_from_breakout_atr": distance_from_breakout_atr,
        "runup_from_support_pct": runup_from_support_pct,
        "headroom_pct": headroom_pct,
        "candle_range_pct": candle_range_pct,
        "relative_strength_72h": rs_72h,
        "relative_strength_valid": bool(df_btc_1h is not None and len(df_btc_1h) > 72),
    }