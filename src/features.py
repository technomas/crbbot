"""Point-in-time feature engineering for the MEXC spot scanner.

Only closed OHLCV rows should be supplied by the exchange client. Levels use prior
candles and never synthesize a resistance level when no real level exists.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np
import pandas as pd


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    return pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)


def wilder_smooth(series: pd.Series, period: int) -> pd.Series:
    """Wilder's RMA, seeded by the first simple average of `period` observations."""
    if period < 1:
        raise ValueError("Wilder smoothing period must be >= 1")
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    result = np.full(len(values), np.nan, dtype=float)
    if len(values) < period or not np.isfinite(values[:period]).all():
        return pd.Series(result, index=series.index, dtype=float)
    result[period - 1] = float(values[:period].mean())
    for i in range(period, len(values)):
        if not np.isfinite(values[i]) or not np.isfinite(result[i - 1]):
            # A broken range series must not silently resume with a fabricated seed.
            break
        result[i] = (result[i - 1] * (period - 1) + values[i]) / period
    return pd.Series(result, index=series.index, dtype=float)


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Wilder's RSI with explicit rising, falling, and flat edge cases."""
    if period < 1:
        raise ValueError("RSI period must be >= 1")
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    n = len(values)
    result = np.full(n, 50.0, dtype=float)
    if n <= period:
        return pd.Series(result, index=series.index, dtype=float)

    delta = np.diff(values)
    gains = np.maximum(delta, 0.0)
    losses = np.maximum(-delta, 0.0)
    avg_gain = np.full(n, np.nan, dtype=float)
    avg_loss = np.full(n, np.nan, dtype=float)

    # Wilder seeds the smoothing with the simple average of the first `period`
    # price changes, then recursively smooths subsequent values.
    seed_gains = gains[:period]
    seed_losses = losses[:period]
    if not np.isfinite(seed_gains).all() or not np.isfinite(seed_losses).all():
        # Invalid inputs are not interpreted as neutral technical evidence.
        return pd.Series(np.full(n, np.nan, dtype=float), index=series.index, dtype=float)
    avg_gain[period] = float(seed_gains.mean())
    avg_loss[period] = float(seed_losses.mean())
    for i in range(period + 1, n):
        gain, loss = gains[i - 1], losses[i - 1]
        if not np.isfinite(gain) or not np.isfinite(loss):
            return pd.Series(np.full(n, np.nan, dtype=float), index=series.index, dtype=float)
        avg_gain[i] = (avg_gain[i - 1] * (period - 1) + gain) / period
        avg_loss[i] = (avg_loss[i - 1] * (period - 1) + loss) / period

    for i in range(period, n):
        gain, loss = avg_gain[i], avg_loss[i]
        if loss == 0 and gain > 0:
            result[i] = 100.0
        elif gain == 0 and loss > 0:
            result[i] = 0.0
        elif gain == 0 and loss == 0:
            result[i] = 50.0
        else:
            rs = gain / loss
            result[i] = 100.0 - (100.0 / (1.0 + rs))
    return pd.Series(result, index=series.index, dtype=float)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Validate OHLCV rows and add indicators without future data."""
    if df is None or df.empty:
        return pd.DataFrame()
    required = ["timestamp", "open", "high", "low", "close", "volume"]
    if not set(required).issubset(df.columns):
        missing = sorted(set(required) - set(df.columns))
        raise ValueError(f"OHLCV dataframe is missing columns: {missing}")

    out = df.copy()
    # Normalize timestamps before sorting/merging; mixed strings/time zones can
    # otherwise silently misalign BTC and token histories.
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True, errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=required).copy()
    finite = np.isfinite(out[["open", "high", "low", "close", "volume"]]).all(axis=1)
    out = out[finite]
    out = out[(out[["open", "high", "low", "close"]] > 0).all(axis=1) & (out["volume"] >= 0)]
    out = out[(out["high"] >= out[["open", "low", "close"]].max(axis=1)) &
              (out["low"] <= out[["open", "high", "close"]].min(axis=1))]
    out = out.drop_duplicates(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    if out.empty:
        return out

    out["ema20"] = ema(out["close"], 20)
    out["ema50"] = ema(out["close"], 50)
    out["vol_sma20_prev"] = out["volume"].rolling(20, min_periods=20).mean().shift(1)
    out["rvol"] = out["volume"] / out["vol_sma20_prev"].replace(0, np.nan)
    tr = true_range(out)
    # Use standard Wilder ATR: simple-average seed followed by recursive smoothing.
    out["atr14"] = wilder_smooth(tr, 14)
    out["atr_pct"] = out["atr14"] / out["close"] * 100.0
    out["rsi14"] = rsi(out["close"], 14)
    return out


def _pivot_indices(values: np.ndarray, k: int, kind: str) -> list[int]:
    """Return confirmed local pivots. A pivot needs k candles after it to confirm."""
    if k < 1 or len(values) < 2 * k + 1:
        return []
    pivots: list[int] = []
    for i in range(k, len(values) - k):
        window = values[i-k:i+k+1]
        value = values[i]
        if not np.isfinite(window).all():
            continue
        if kind == "low":
            if value == np.min(window) and np.any(window[:k] > value) and np.any(window[k+1:] > value):
                pivots.append(i)
        else:
            if value == np.max(window) and np.any(window[:k] < value) and np.any(window[k+1:] < value):
                pivots.append(i)
    return pivots


def compute_structure_flags(
    df: pd.DataFrame,
    recent: int = 20,
    prior: int = 40,
    pivot_k: int = 2,
) -> tuple[bool, bool, bool, bool, bool]:
    """Compute higher-low/high using confirmed swing pivots, plus contractions."""
    if df is None or len(df) < recent + prior:
        return False, False, False, False, False
    lows = df["low"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    low_pivots = _pivot_indices(lows, pivot_k, "low")
    high_pivots = _pivot_indices(highs, pivot_k, "high")
    recent_start = len(df) - recent

    recent_lows = [i for i in low_pivots if i >= recent_start]
    previous_lows = [i for i in low_pivots if i < recent_start]
    recent_highs = [i for i in high_pivots if i >= recent_start]
    previous_highs = [i for i in high_pivots if i < recent_start]
    higher_low = bool(recent_lows and previous_lows and lows[recent_lows[-1]] > lows[previous_lows[-1]] * 1.001)
    higher_high = bool(recent_highs and previous_highs and highs[recent_highs[-1]] > highs[previous_highs[-1]] * 1.001)

    recent_df = df.iloc[-recent:]
    prior_df = df.iloc[-(recent + prior):-recent]
    recent_min = float(recent_df["low"].min())
    prior_min = float(prior_df["low"].min())
    range_recent = ((float(recent_df["high"].max()) - recent_min) / recent_min * 100) if recent_min > 0 else np.inf
    range_prior = ((float(prior_df["high"].max()) - prior_min) / prior_min * 100) if prior_min > 0 else np.inf
    range_contraction = bool(np.isfinite(range_prior) and range_prior > 0 and range_recent < range_prior * 0.85)

    tr = true_range(df)
    atr10 = tr.rolling(10, min_periods=10).mean().iloc[-1]
    atr30 = tr.rolling(30, min_periods=30).mean().iloc[-1]
    atr_contraction = bool(pd.notna(atr10) and pd.notna(atr30) and atr30 > 0 and atr10 < atr30 * 0.90)
    vol_recent = float(recent_df["volume"].mean())
    vol_prior = float(prior_df["volume"].mean())
    volume_dry_up = bool(np.isfinite(vol_recent) and np.isfinite(vol_prior) and vol_prior > 0 and vol_recent < vol_prior * 0.90)
    return higher_low, higher_high, range_contraction, atr_contraction, volume_dry_up


def get_recent_levels(
    df: pd.DataFrame,
    lookback: int = 168,
    exclude_last: int = 1,
    support_lookback: Optional[int] = 72,
    fractal_k: int = 3,
) -> tuple[float, float, float]:
    """Return prior-range breakout threshold, support, and genuine overhead resistance.

    The signal candle is excluded from level construction. No synthetic +10% resistance
    is fabricated: when no confirmed overhead pivot exists after a breakout, NaN is returned.
    Before breakout, the prior-range high is the relevant resistance threshold.
    """
    if df is None or df.empty or not {"high", "low", "close"}.issubset(df.columns):
        return np.nan, np.nan, np.nan
    hist = df.iloc[:-exclude_last] if exclude_last > 0 and len(df) > exclude_last else df
    if hist.empty:
        return np.nan, np.nan, np.nan
    rlb = max(5, int(lookback))
    slb = max(5, int(support_lookback or lookback))
    resistance_window = hist.iloc[-rlb:]
    support_window = hist.iloc[-slb:]
    resistance = float(resistance_window["high"].max())
    support = float(support_window["low"].min())
    current_close = float(df["close"].iloc[-1])

    # Candidate levels are actual observed highs: confirmed local swing highs plus the
    # prior-range maximum. The closest overhead level is used, not a fabricated extension.
    highs = hist["high"].to_numpy(dtype=float)
    pivots = _pivot_indices(highs, max(1, int(fractal_k)), "high")
    levels = {float(highs[i]) for i in pivots if highs[i] > current_close * 1.0005}
    if resistance > current_close * 1.0005:
        levels.add(resistance)
    overhead = min(levels) if levels else np.nan
    return resistance, support, float(overhead)


def _relative_strength_detail(df_coin: pd.DataFrame, df_btc: pd.DataFrame, periods: int = 72) -> tuple[float, bool]:
    """Return matched-timestamp relative strength over elapsed hours, or invalid if gaps are large."""
    if df_coin is None or df_btc is None or df_coin.empty or df_btc.empty:
        return 0.0, False
    if not {"timestamp", "close"}.issubset(df_coin.columns) or not {"timestamp", "close"}.issubset(df_btc.columns):
        return 0.0, False
    coin = df_coin[["timestamp", "close"]].copy()
    btc = df_btc[["timestamp", "close"]].copy()
    joined = coin.merge(btc, on="timestamp", how="inner", suffixes=("_coin", "_btc")).dropna().sort_values("timestamp").reset_index(drop=True)
    if len(joined) < 2:
        return 0.0, False
    latest_time = pd.Timestamp(joined["timestamp"].iloc[-1])
    desired_start = latest_time - pd.Timedelta(hours=int(periods))
    eligible = joined.index[joined["timestamp"] <= desired_start]
    if len(eligible) == 0:
        return 0.0, False
    start_i = int(eligible[-1])
    start_time = pd.Timestamp(joined["timestamp"].iloc[start_i])
    elapsed_hours = (latest_time - start_time).total_seconds() / 3600.0
    # Do not call a sparse 72-candle sample a 72-hour return. Allow at most two bars of drift.
    if abs(elapsed_hours - periods) > 2.0:
        return 0.0, False
    c0, c1 = float(joined["close_coin"].iloc[start_i]), float(joined["close_coin"].iloc[-1])
    b0, b1 = float(joined["close_btc"].iloc[start_i]), float(joined["close_btc"].iloc[-1])
    if min(c0, c1, b0, b1) <= 0:
        return 0.0, False
    return ((c1 / c0 - 1.0) - (b1 / b0 - 1.0)) * 100.0, True


def relative_strength(df_coin: pd.DataFrame, df_btc: pd.DataFrame, periods: int = 72) -> float:
    """Coin return minus BTC return over an elapsed-time-aligned window; 0 if invalid."""
    value, valid = _relative_strength_detail(df_coin, df_btc, periods)
    return value if valid else 0.0


def build_feature_snapshot(
    df_1h: pd.DataFrame,
    df_4h: pd.DataFrame,
    df_btc_1h: Optional[pd.DataFrame],
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Build a point-in-time snapshot from validated, closed candles."""
    strat = settings["strategy"]
    min_bars = int(strat.get("min_bars", 80))
    if df_1h is None or df_4h is None or df_1h.empty or df_4h.empty:
        return {"valid": False, "invalid_reason": "missing 1h or 4h candles"}
    if len(df_1h) < min_bars or len(df_4h) < 50:
        return {"valid": False, "invalid_reason": "insufficient closed candles"}

    last_1h, last_4h = df_1h.iloc[-1], df_4h.iloc[-1]
    close = float(last_1h["close"])
    if not np.isfinite(close) or close <= 0:
        return {"valid": False, "invalid_reason": "invalid latest close"}

    resistance, support, overhead = get_recent_levels(
        df_1h,
        lookback=int(strat.get("resistance_lookback", 168)),
        support_lookback=int(strat.get("support_lookback", 72)),
        exclude_last=1,
        fractal_k=int(strat.get("fractal_k", 3)),
    )
    if not np.isfinite(resistance) or not np.isfinite(support) or resistance <= 0 or support <= 0:
        return {"valid": False, "invalid_reason": "could not build valid support/resistance levels"}

    atr = float(last_1h["atr14"]) if pd.notna(last_1h["atr14"]) else close * 0.01
    atr_pct = float(last_1h["atr_pct"]) if pd.notna(last_1h["atr_pct"]) else 1.0
    rvol = float(last_1h["rvol"]) if pd.notna(last_1h["rvol"]) else 0.0
    rsi_14 = float(last_1h["rsi14"]) if pd.notna(last_1h["rsi14"]) else 50.0
    higher_low, higher_high, range_contraction, atr_contraction, volume_dry_up = compute_structure_flags(
        df_1h, pivot_k=int(strat.get("fractal_k", 3))
    )

    close_above_ema20 = bool(close > last_1h["ema20"]) if pd.notna(last_1h["ema20"]) else False
    close_above_ema50 = bool(close > last_1h["ema50"]) if pd.notna(last_1h["ema50"]) else False
    uptrend_1h = bool(close_above_ema20 and last_1h["ema20"] > last_1h["ema50"]) if pd.notna(last_1h["ema20"]) and pd.notna(last_1h["ema50"]) else False
    downtrend_1h = bool(close < last_1h["ema20"] and last_1h["ema20"] < last_1h["ema50"]) if pd.notna(last_1h["ema20"]) and pd.notna(last_1h["ema50"]) else False

    close_4h = float(last_4h["close"])
    close_above_ema20_4h = bool(close_4h > last_4h["ema20"]) if pd.notna(last_4h["ema20"]) else False
    close_above_ema50_4h = bool(close_4h > last_4h["ema50"]) if pd.notna(last_4h["ema50"]) else False
    uptrend_4h = bool(close_above_ema20_4h and last_4h["ema20"] > last_4h["ema50"]) if pd.notna(last_4h["ema20"]) and pd.notna(last_4h["ema50"]) else False
    downtrend_4h = bool(close_4h < last_4h["ema20"] and last_4h["ema20"] < last_4h["ema50"]) if pd.notna(last_4h["ema20"]) and pd.notna(last_4h["ema50"]) else False

    distance_from_breakout_pct = ((close - resistance) / resistance * 100.0) if close > resistance > 0 else 0.0
    distance_from_breakout_atr = ((close - resistance) / atr) if close > resistance and atr > 0 else 0.0
    runup_from_support_pct = ((close - support) / support * 100.0) if support > 0 else 0.0
    drawdown_from_lookback_high_pct = max(0.0, (resistance - close) / resistance * 100.0)
    headroom_pct = ((overhead - close) / close * 100.0) if np.isfinite(overhead) and overhead > close else None
    low_1h = float(last_1h["low"])
    candle_range_pct = ((float(last_1h["high"]) - low_1h) / low_1h * 100.0) if low_1h > 0 else 0.0
    rs_72h, rs_valid = _relative_strength_detail(df_1h, df_btc_1h, periods=72)

    return {
        "valid": True,
        "close": close,
        "signal_candle_open_time": pd.Timestamp(last_1h["timestamp"]).isoformat(),
        "signal_candle_close_time": (pd.Timestamp(last_1h["timestamp"]) + pd.Timedelta(hours=1)).isoformat(),
        "resistance": resistance,
        "support": support,
        "next_resistance": overhead if np.isfinite(overhead) else None,
        "atr": max(0.0, atr),
        "atr_pct": max(0.0, atr_pct),
        "rvol": max(0.0, rvol),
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
        "drawdown_from_lookback_high_pct": drawdown_from_lookback_high_pct,
        "range_history_bars": min(int(strat.get("resistance_lookback", 168)), max(0, len(df_1h) - 1)),
        "support_history_bars": min(int(strat.get("support_lookback", 72)), max(0, len(df_1h) - 1)),
        "headroom_pct": headroom_pct,
        "candle_range_pct": candle_range_pct,
        "relative_strength_72h": rs_72h,
        "relative_strength_valid": rs_valid,
    }
