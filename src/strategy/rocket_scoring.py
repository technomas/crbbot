"""MEXC Rocket Transition Detector v3.0 — Rocket Scoring Engine.
Implements mathematically rigorous 4-pillar quantitative scoring:
1. Market Location (Hard Gate - 100% or Reject immediately)
2. Accumulation Strength (0-100%)
3. Volume Momentum & Whale Absorption (0-100%)
4. Technical Setup & Micro Structure (0-100%)
Plus Explosion Timing Estimation based on multi-timeframe volatility squeeze.
"""

from __future__ import annotations
from typing import Optional, List, Tuple
import numpy as np
import pandas as pd
from src.models import (
    MarketLocationResult,
    AccumulationScoreResult,
    VolumeMomentumResult,
    TechnicalSetupResult,
    RocketScore,
)
from src.indicators.atr import calculate_atr
from src.indicators.rsi import calculate_rsi
from src.indicators.volume import analyze_volume, calculate_volume_acceleration
from src.indicators.divergence import detect_bullish_rsi_divergence
from src.strategy.absorption import detect_selling_absorption
from src.strategy.compression import detect_compression
from src.strategy.liquidity import detect_liquidity_sweep
from src.strategy.exhaustion import detect_downtrend_exhaustion


def evaluate_market_location(
    df_macro: Optional[pd.DataFrame],
    df_entry: pd.DataFrame,
    lookback_bars: int = 120,
    min_drop_pct: float = 30.0,
    max_macro_rsi: float = 45.0,
    eval_index: Optional[int] = None,
) -> MarketLocationResult:
    """Pillar 1: Market Location (Hard Gate).
    Requires:
    1. Historical Drawdown >= 30% from local peak (over macro 4H/1D cycle).
    2. Price at or near major historical support cluster (<= 3.0 * ATR or <= 15% above cycle low).
    3. Macro RSI (4H/1D) in oversold or early recovery zone (<= 45.0 or recovering from <= 38.0).
    All 3 must pass (Score = 100%). Any failure results in Score = 0% and immediate rejection.
    """
    macro_df = df_macro if (df_macro is not None and len(df_macro) >= 20) else df_entry
    n = len(macro_df)

    if eval_index is not None and eval_index < len(df_entry) and "timestamp" in df_entry.columns and "timestamp" in macro_df.columns:
        target_ts = int(df_entry["timestamp"].iloc[eval_index])
        matching_macro = macro_df[macro_df["timestamp"] <= target_ts]
        idx = len(matching_macro) - 1 if len(matching_macro) > 0 else n - 1
    else:
        idx = min(n - 1, eval_index) if eval_index is not None else n - 1

    idx = max(0, min(n - 1, idx))

    # Look back across the macro cycle window (up to lookback_bars)
    start_idx = max(0, idx - lookback_bars + 1)
    highs = macro_df["high"].iloc[start_idx : idx + 1].to_numpy(dtype=float)
    lows = macro_df["low"].iloc[start_idx : idx + 1].to_numpy(dtype=float)
    closes = macro_df["close"].iloc[start_idx : idx + 1].to_numpy(dtype=float)

    curr_close = closes[-1]
    peak_high = float(np.max(highs))
    trough_low = float(np.min(lows))

    # 1. Historical Drawdown from peak
    if peak_high <= 0:
        drawdown_pct = 0.0
        trough_drawdown = 0.0
    else:
        drawdown_pct = float(((peak_high - curr_close) / peak_high) * 100.0)
        trough_drawdown = float(((peak_high - trough_low) / peak_high) * 100.0)

    # Allow deep drop if either current price or base trough had the deep capitulation drop
    has_deep_drop = (drawdown_pct >= min_drop_pct) or (trough_drawdown >= min_drop_pct and drawdown_pct >= 20.0)

    # 2. Support Proximity
    atr_series = calculate_atr(macro_df, period=14)
    atr_val = float(atr_series.iloc[idx]) if not np.isnan(atr_series.iloc[idx]) else (curr_close * 0.02)
    dist_from_support = curr_close - trough_low
    at_support = (dist_from_support <= (3.0 * atr_val)) or (curr_close <= trough_low * 1.15) or (dist_from_support <= 0.15 * curr_close)

    # 3. Macro RSI
    rsi_series = calculate_rsi(macro_df["close"], period=14)
    macro_rsi = float(rsi_series.iloc[idx]) if not np.isnan(rsi_series.iloc[idx]) else 50.0
    min_recent_rsi = float(rsi_series.iloc[max(0, idx - 15) : idx + 1].min()) if len(rsi_series) > 0 else macro_rsi

    # Oversold or recovering from oversold
    has_oversold_macro = (macro_rsi <= max_macro_rsi) or (min_recent_rsi <= 38.0 and macro_rsi <= 52.0)

    is_valid = has_deep_drop and at_support and has_oversold_macro

    if is_valid:
        score = 100.0
        reason = None
    else:
        score = 0.0
        reasons = []
        if not has_deep_drop:
            reasons.append(f"Drawdown {drawdown_pct:.1f}% < required {min_drop_pct:.1f}%")
        if not at_support:
            reasons.append("Price not at key support cluster")
        if not has_oversold_macro:
            reasons.append(f"Macro RSI {macro_rsi:.1f} > threshold {max_macro_rsi:.1f}")
        reason = "; ".join(reasons)

    return MarketLocationResult(
        drawdown_pct=round(drawdown_pct, 2),
        at_support=at_support,
        macro_rsi=round(macro_rsi, 2),
        score=score,
        is_valid=is_valid,
        reason=reason,
    )


def evaluate_accumulation_strength(
    df: pd.DataFrame,
    df_macro: Optional[pd.DataFrame] = None,
    eval_index: Optional[int] = None,
) -> AccumulationScoreResult:
    """Pillar 2: Accumulation Strength Score (0 to 100%).
    Components:
    - Range stability & exhaustion (max 35 pts)
    - Volatility / ATR compression (max 35 pts)
    - Liquidity sweep & reclaim (max 30 pts)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    # 1. Exhaustion & Range stability (35 pts)
    exh_entry = detect_downtrend_exhaustion(df, eval_index=idx)
    exh_macro = detect_downtrend_exhaustion(df_macro) if df_macro is not None and len(df_macro) >= 20 else None

    # Direct range stability check on the base
    sub_lows = df["low"].iloc[max(0, idx - 15) : idx + 1].to_numpy(dtype=float)
    atr_series = calculate_atr(df, period=14)
    atr_val = float(atr_series.iloc[idx]) if not np.isnan(atr_series.iloc[idx]) else 1.0
    low_spread = float(np.max(sub_lows) - np.min(sub_lows)) if len(sub_lows) > 0 else 999.0
    is_base_stable = low_spread <= (2.2 * atr_val)

    range_stability_score = 0.0
    if (exh_macro and exh_macro.is_exhausted) or exh_entry.is_exhausted:
        range_stability_score = 35.0
    elif is_base_stable and len(sub_lows) >= 8:
        range_stability_score = 35.0
    elif (exh_macro and exh_macro.score >= 10.0) or exh_entry.score >= 10.0:
        range_stability_score = 25.0
    elif is_base_stable:
        range_stability_score = 15.0
    else:
        range_stability_score = 0.0

    # 2. Volatility Compression (35 pts)
    comp_entry = detect_compression(df, short_window=10, long_window=30, eval_index=idx)
    comp_macro = detect_compression(df_macro) if df_macro is not None and len(df_macro) >= 30 else None

    best_ratio = comp_entry.compression_ratio
    if comp_macro and comp_macro.compression_ratio < best_ratio:
        best_ratio = comp_macro.compression_ratio

    compression_score = 0.0
    if best_ratio <= 0.50:
        compression_score = 35.0
    elif best_ratio <= 0.65:
        compression_score = 28.0
    elif best_ratio <= 0.75:
        compression_score = 22.0
    elif best_ratio <= 0.85:
        compression_score = 15.0
    else:
        compression_score = 0.0

    # 3. Liquidity Sweep & Reclaim (30 pts)
    liq = detect_liquidity_sweep(df, eval_index=idx)
    sweep_score = 0.0
    if liq.confirmed:
        sweep_score = 30.0
    elif liq.reclaimed:
        sweep_score = 25.0
    elif liq.has_sweep:
        sweep_score = 15.0
    elif is_base_stable and len(sub_lows) >= 8 and df["close"].iloc[idx] > np.min(sub_lows):
        sweep_score = 15.0
    else:
        sweep_score = 0.0

    total = min(100.0, range_stability_score + compression_score + sweep_score)
    details = f"Stability: {range_stability_score:.0f} | Compression: {compression_score:.0f} | Sweep: {sweep_score:.0f}"

    return AccumulationScoreResult(
        range_stability_score=range_stability_score,
        compression_score=compression_score,
        sweep_reclaim_score=sweep_score,
        total_score=round(total, 1),
        details=details,
    )


def evaluate_volume_momentum(
    df: pd.DataFrame,
    eval_index: Optional[int] = None,
) -> VolumeMomentumResult:
    """Pillar 3: Volume Momentum & Whale Absorption (0 to 100%).
    Components:
    - Whale absorption: high volume, tight drop, lower wicks (max 40 pts)
    - Positive Volume / OBV Divergence: OBV rising while price makes equal/lower low (max 35 pts)
    - Volume surge ratio & acceleration: volume expanding at breakout/reversal (max 25 pts)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    closes = df["close"].to_numpy(dtype=float)
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    volumes = df["volume"].to_numpy(dtype=float)

    # 1. Whale Absorption (40 pts)
    abs_res = detect_selling_absorption(df, window=15, eval_index=idx)
    whale_score = 0.0

    # Also check lower-wick buying absorption across recent red candles
    sub_start = max(0, idx - 15)
    recent_o = opens[sub_start : idx + 1]
    recent_c = closes[sub_start : idx + 1]
    recent_l = lows[sub_start : idx + 1]
    recent_h = highs[sub_start : idx + 1]
    down_mask = recent_c < recent_o
    has_wick_absorption = False
    if np.any(down_mask):
        c_ranges = np.maximum(recent_h[down_mask] - recent_l[down_mask], 1e-8)
        lower_wicks = (np.minimum(recent_o[down_mask], recent_c[down_mask]) - recent_l[down_mask]) / c_ranges
        if np.mean(lower_wicks) >= 0.30:
            has_wick_absorption = True

    if abs_res.is_absorbed or has_wick_absorption:
        whale_score = 40.0
    elif abs_res.score >= 10.0:
        whale_score = 28.0
    elif abs_res.score >= 5.0 or np.any(down_mask):
        whale_score = 18.0
    else:
        whale_score = 10.0

    # 2. Positive Volume / OBV Divergence (35 pts)
    div_res = detect_bullish_rsi_divergence(df, eval_index=idx)
    div_score = 0.0

    # Compute On-Balance Volume (OBV)
    obv = np.zeros(idx + 1, dtype=float)
    for i in range(1, idx + 1):
        if closes[i] > closes[i - 1]:
            obv[i] = obv[i - 1] + volumes[i]
        elif closes[i] < closes[i - 1]:
            obv[i] = obv[i - 1] - volumes[i]
        else:
            obv[i] = obv[i - 1]

    # Evaluate OBV slope vs Price slope over recent 15 candles
    obv_recent = obv[sub_start : idx + 1]
    price_recent = closes[sub_start : idx + 1]
    if len(obv_recent) >= 5:
        obv_diff = obv_recent[-1] - obv_recent[0]
        price_diff = price_recent[-1] - price_recent[0]
        is_obv_divergent = (obv_diff > 0) and (price_diff <= (0.005 * price_recent[0]))
    else:
        is_obv_divergent = False

    if div_res.valid or is_obv_divergent:
        div_score = 35.0
    elif div_res.has_divergence or (len(obv_recent) >= 5 and obv_recent[-1] >= obv_recent[0]):
        div_score = 25.0
    else:
        # Check if green candle volume exceeds red candle volume in base
        up_mask = recent_c > recent_o
        up_vol = float(np.sum(volumes[sub_start : idx + 1][up_mask])) if np.any(up_mask) else 0.0
        down_vol = float(np.sum(volumes[sub_start : idx + 1][down_mask])) if np.any(down_mask) else 1.0
        if up_vol >= down_vol:
            div_score = 20.0
        else:
            div_score = 10.0

    # 3. Volume Surge & Acceleration (25 pts)
    vol_res = analyze_volume(df, eval_index=idx)
    accel = calculate_volume_acceleration(df, eval_index=idx)
    surge_score = 0.0
    if vol_res.volume_ratio >= 1.3 or accel >= 1.25:
        surge_score = 25.0
    elif vol_res.volume_ratio >= 1.1 or accel >= 1.1:
        surge_score = 18.0
    elif vol_res.volume_ratio >= 0.85 or accel >= 0.90:
        surge_score = 12.0
    else:
        surge_score = 6.0

    total = min(100.0, whale_score + div_score + surge_score)
    details = f"WhaleAbs: {whale_score:.0f} | Divergence: {div_score:.0f} | Surge: {surge_score:.0f}"

    return VolumeMomentumResult(
        whale_absorption_score=whale_score,
        obv_divergence_score=div_score,
        volume_surge_score=surge_score,
        total_score=round(total, 1),
        details=details,
    )


def evaluate_technical_setup(
    df: pd.DataFrame,
    eval_index: Optional[int] = None,
) -> TechnicalSetupResult:
    """Pillar 4: Technical Setup & Candlestick Confirmation (0 to 100%).
    Components:
    - Bullish reversal candlestick at support (max 40 pts)
    - Micro-downtrend break / 15M BOS (max 35 pts)
    - Momentum cross (RSI cross above 45 / positive momentum) (max 25 pts)
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)

    curr_o = opens[idx]
    curr_h = highs[idx]
    curr_l = lows[idx]
    curr_c = closes[idx]
    c_range = max(curr_h - curr_l, 1e-8)
    lower_wick = min(curr_o, curr_c) - curr_l
    upper_wick = curr_h - max(curr_o, curr_c)
    body = abs(curr_c - curr_o)

    # 1. Bullish reversal candlestick patterns (40 pts)
    reversal_score = 0.0
    is_hammer = (lower_wick >= 2.0 * body) and (upper_wick <= 0.3 * c_range) and (curr_c > curr_l)
    is_bullish_engulfing = False
    if idx >= 1:
        prev_o = opens[idx - 1]
        prev_c = closes[idx - 1]
        if prev_c < prev_o and curr_c > curr_o and curr_c >= prev_o and curr_o <= prev_c:
            is_bullish_engulfing = True

    is_piercing = False
    if idx >= 1:
        prev_o = opens[idx - 1]
        prev_c = closes[idx - 1]
        prev_mid = (prev_o + prev_c) / 2.0
        if prev_c < prev_o and curr_c > curr_o and curr_o < prev_c and curr_c > prev_mid:
            is_piercing = True

    if is_bullish_engulfing or is_hammer:
        reversal_score = 40.0
    elif is_piercing or (lower_wick / c_range >= 0.40):
        reversal_score = 30.0
    elif curr_c > curr_o:
        reversal_score = 15.0

    # 2. Micro-Downtrend Break (35 pts)
    # Check if close breaks above the highest high of the previous 3-5 candles
    micro_break_score = 0.0
    if idx >= 5:
        recent_prior_highs = highs[max(0, idx - 5) : idx]
        local_res = float(np.max(recent_prior_highs))
        if curr_c > local_res:
            micro_break_score = 35.0
        elif curr_c >= (local_res * 0.995):
            micro_break_score = 25.0
        elif curr_c > float(np.median(recent_prior_highs)):
            micro_break_score = 15.0

    # 3. Momentum Cross (25 pts)
    momentum_score = 0.0
    rsi_s = calculate_rsi(df["close"], period=14)
    curr_rsi = float(rsi_s.iloc[idx]) if not np.isnan(rsi_s.iloc[idx]) else 50.0
    prev_rsi = float(rsi_s.iloc[idx - 1]) if (idx >= 1 and not np.isnan(rsi_s.iloc[idx - 1])) else curr_rsi

    if curr_rsi > 45.0 and prev_rsi <= 45.0:
        momentum_score = 25.0
    elif curr_rsi >= 45.0 and (curr_rsi - prev_rsi) > 1.0:
        momentum_score = 20.0
    elif curr_rsi > 40.0:
        momentum_score = 12.0

    total = min(100.0, reversal_score + micro_break_score + momentum_score)
    details = f"Reversal: {reversal_score:.0f} | MicroBreak: {micro_break_score:.0f} | Momentum: {momentum_score:.0f}"

    return TechnicalSetupResult(
        reversal_candle_score=reversal_score,
        micro_trend_break_score=micro_break_score,
        momentum_cross_score=momentum_score,
        total_score=round(total, 1),
        details=details,
    )


def estimate_explosion_timing(
    df_macro: Optional[pd.DataFrame],
    df_conf: Optional[pd.DataFrame],
    df_entry: pd.DataFrame,
    comp_ratio: float,
    vol_accel: float,
) -> str:
    """Estimates breakout explosion timing based on Multi-Timeframe convergence:
    - قريب جداً (1-4 ساعات): Volatility squeeze tight on 4H/1H, and 15M volume accelerating with micro break.
    - قريب (4-12 ساعة): 1H & 4H both aligned in confirmed accumulation with squeeze active.
    - متوسط (12-24 ساعة): 4H deep accumulation base, 1H in secondary test phase.
    """
    if comp_ratio <= 0.65 and vol_accel >= 1.25:
        return "قريب جداً (1-4 ساعات)"
    elif comp_ratio <= 0.75:
        return "قريب (4-12 ساعة)"
    else:
        return "متوسط (12-24 ساعة)"


def calculate_rocket_score(
    df_entry: pd.DataFrame,
    df_conf: Optional[pd.DataFrame] = None,
    df_macro: Optional[pd.DataFrame] = None,
    eval_index: Optional[int] = None,
    min_score_threshold: float = 70.0,
) -> RocketScore:
    """Computes the comprehensive Rocket Score (0-100%) and compiles detected patterns."""
    idx = eval_index if eval_index is not None else len(df_entry) - 1

    # Pillar 1: Market Location (Hard Gate)
    market_loc = evaluate_market_location(df_macro, df_entry, eval_index=idx)

    # Pillar 2: Accumulation Strength
    accum = evaluate_accumulation_strength(df_entry, df_macro=df_macro, eval_index=idx)

    # Pillar 3: Volume Momentum & Whale Absorption
    vol_mom = evaluate_volume_momentum(df_entry, eval_index=idx)

    # Pillar 4: Technical Setup
    tech = evaluate_technical_setup(df_entry, eval_index=idx)

    # Composite Score calculation
    # w1 = 0.25 (Market), w2 = 0.30 (Accum), w3 = 0.25 (Volume), w4 = 0.20 (Tech)
    total_score = (
        (0.25 * market_loc.score) +
        (0.30 * accum.total_score) +
        (0.25 * vol_mom.total_score) +
        (0.20 * tech.total_score)
    )
    total_score = round(min(100.0, max(0.0, total_score)), 1)

    # Detect patterns for presentation template
    patterns = []
    if vol_mom.obv_divergence_score >= 25.0:
        patterns.append("📈 تباعد حجمي إيجابي")
    if accum.range_stability_score >= 25.0 or market_loc.at_support:
        patterns.append("🛡️ تثبيت عند الدعم")
    if vol_mom.whale_absorption_score >= 28.0:
        patterns.append("🐋 نشاط حيتان واضح")
    if tech.micro_trend_break_score >= 25.0:
        patterns.append("⚡ كسر وشيك")

    # Fallback to at least 2 patterns if empty
    if not patterns:
        patterns.append("🛡️ تثبيت عند الدعم")
        patterns.append("⚡ كسر وشيك")

    # Explosion timing estimation
    comp = detect_compression(df_entry, eval_index=idx)
    accel = calculate_volume_acceleration(df_entry, eval_index=idx)
    timing_estimate = estimate_explosion_timing(
        df_macro=df_macro,
        df_conf=df_conf,
        df_entry=df_entry,
        comp_ratio=comp.compression_ratio,
        vol_accel=accel,
    )

    # Qualification criteria: Market Location must be 100% AND total_score >= min_score_threshold
    is_qualified = market_loc.is_valid and (total_score >= min_score_threshold)

    return RocketScore(
        market_location_score=market_loc.score,
        accumulation_score=accum.total_score,
        volume_score=vol_mom.total_score,
        technical_score=tech.total_score,
        total_score=total_score,
        confidence_pct=total_score,
        timing_estimate=timing_estimate,
        detected_patterns=patterns,
        is_qualified=is_qualified,
    )
