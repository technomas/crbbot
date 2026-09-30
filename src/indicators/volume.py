"""Volume strength and baseline analysis.
Enforces shift(1) rolling baseline so current candle is strictly excluded from baseline calculation.
Includes Volume Acceleration calculation (short-term median / long-term median).
"""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import VolumeAnalysis


def calculate_volume_acceleration(
    df: pd.DataFrame,
    short_window: Optional[int] = None,
    long_window: Optional[int] = None,
    eval_index: int = -1,
) -> float:
    """Calculates Volume Acceleration without future leakage.

    Formula:
    short_volume = median(volume.shift(1).rolling(short_window))
    long_volume = median(volume.shift(1).rolling(long_window))
    volume_acceleration = short_volume / long_volume
    """
    cfg_vol = config.strategy.volume
    s_win = short_window or cfg_vol.acceleration_short_window
    l_win = long_window or cfg_vol.acceleration_long_window

    volumes = df["volume"]
    shifted_vols = volumes.shift(1)

    short_med_series = shifted_vols.rolling(window=s_win, min_periods=max(3, s_win // 2)).median()
    long_med_series = shifted_vols.rolling(window=l_win, min_periods=max(5, l_win // 2)).median()

    idx = eval_index if eval_index >= 0 else len(df) + eval_index

    s_med = float(short_med_series.iloc[idx]) if not np.isnan(short_med_series.iloc[idx]) else 0.0
    l_med = float(long_med_series.iloc[idx]) if not np.isnan(long_med_series.iloc[idx]) else 0.0

    if l_med <= 0:
        return 1.0

    return round(s_med / l_med, 2)


def analyze_volume(
    df: pd.DataFrame,
    median_window: Optional[int] = None,
    required_ratio: Optional[float] = None,
    eval_index: int = -1,
) -> VolumeAnalysis:
    """Calculates shifted rolling median volume baseline and evaluates volume strength and acceleration.

    Strict Anti-Lookahead requirement:
    baseline = volume.shift(1).rolling(window).median()
    volume_ratio = current_volume / baseline
    volume_acceleration = short_median / long_median
    """
    cfg_vol = config.strategy.volume
    med_win = median_window or cfg_vol.ratio_window
    req_ratio = required_ratio or cfg_vol.min_volume_ratio

    volumes = df["volume"]
    shifted_vols = volumes.shift(1)
    rolling_median = shifted_vols.rolling(window=med_win, min_periods=max(5, med_win // 2)).median()

    # Index handling
    idx = eval_index if eval_index >= 0 else len(df) + eval_index
    curr_vol = float(volumes.iloc[idx])
    baseline_vol = float(rolling_median.iloc[idx]) if not np.isnan(rolling_median.iloc[idx]) else 0.0

    if baseline_vol <= 0 or np.isnan(baseline_vol):
        # Fallback to mean of strictly preceding bars
        prior_slice = volumes.iloc[max(0, idx - med_win):idx]
        baseline_vol = float(prior_slice.mean()) if len(prior_slice) > 0 else max(curr_vol, 1e-8)
        if baseline_vol <= 0 or np.isnan(baseline_vol):
            baseline_vol = max(curr_vol, 1e-8)

    ratio = curr_vol / baseline_vol

    # Volume Acceleration calculation
    acceleration = calculate_volume_acceleration(
        df,
        short_window=cfg_vol.acceleration_short_window,
        long_window=cfg_vol.acceleration_long_window,
        eval_index=idx,
    )

    # Scoring out of 20 points:
    # Combines ratio and acceleration
    score = 0.0
    if ratio >= 2.0:
        score += 12.0
    elif ratio >= 1.5:
        score += 9.0
    elif ratio >= 1.2:
        score += 6.0
    elif ratio >= 1.0:
        score += 3.0

    if acceleration >= 1.4:
        score += 8.0
    elif acceleration >= 1.2:
        score += 5.0
    elif acceleration >= 1.1:
        score += 3.0

    score = min(20.0, score)

    is_confirmed = ratio >= req_ratio
    is_accel_confirmed = acceleration >= cfg_vol.min_volume_acceleration

    return VolumeAnalysis(
        current_volume=curr_vol,
        baseline_volume=baseline_vol,
        volume_ratio=round(ratio, 2),
        volume_acceleration=acceleration,
        is_volume_confirmed=is_confirmed,
        is_acceleration_confirmed=is_accel_confirmed,
        volume_strength=round(ratio, 2),
        volume_score=score,
    )
