"""Volatility and Candle Range Compression Detector.
Identifies when market volatility tightens prior to an explosive expansion.
Compares short-term candle range median against long-term candle range median.
"""

from __future__ import annotations
from typing import Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import CompressionMetrics


def detect_compression(
    df: pd.DataFrame,
    short_window: Optional[int] = None,
    long_window: Optional[int] = None,
    max_compression_ratio: Optional[float] = None,
    eval_index: Optional[int] = None,
) -> CompressionMetrics:
    """Calculates range percentage and checks if short-term range has contracted relative to long-term.

    Mathematical Definition:
    range_pct[t] = (High[t] - Low[t]) / Close[t]
    short_median = median(range_pct[idx - short_window : idx])
    long_median = median(range_pct[idx - long_window : idx])
    compression_ratio = short_median / long_median

    If compression_ratio <= max_compression_ratio -> Volatility Compression Confirmed!
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    cfg_comp = config.strategy.compression
    s_win = short_window or cfg_comp.short_window
    l_win = long_window or cfg_comp.long_window
    max_ratio = max_compression_ratio or cfg_comp.max_compression_ratio

    if idx < l_win:
        return CompressionMetrics(
            is_compressed=False,
            score=0.0,
            details="Insufficient candles for compression calculation",
        )

    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)

    # Calculate range percentage array causally up to idx
    candle_ranges = (highs[: idx + 1] - lows[: idx + 1]) / np.maximum(closes[: idx + 1], 1e-8)

    short_slice = candle_ranges[idx - s_win + 1 : idx + 1]
    long_slice = candle_ranges[idx - l_win + 1 : idx + 1]
    prior_slice = candle_ranges[max(0, idx - l_win + 1) : max(1, idx - s_win + 1)]

    short_med = float(np.median(short_slice))
    long_med = float(np.median(long_slice))
    if len(prior_slice) > 0:
        prior_med = float(np.median(prior_slice))
        long_med = max(long_med, prior_med)

    compression_ratio = short_med / max(long_med, 1e-8)

    is_compressed = compression_ratio <= max_ratio

    # Scoring (0 to 20 points):
    # compression_ratio <= 0.50 -> 20 pts
    # compression_ratio <= 0.60 -> 16 pts
    # compression_ratio <= 0.70 -> 12 pts
    # compression_ratio <= 0.80 -> 6 pts
    # compression_ratio > 0.80 -> 0 pts
    if compression_ratio <= 0.50:
        score = 20.0
    elif compression_ratio <= 0.60:
        score = 16.0
    elif compression_ratio <= 0.70:
        score = 12.0
    elif compression_ratio <= 0.80:
        score = 6.0
    else:
        score = 0.0

    details = (
        f"ShortMed: {short_med * 100:.2f}% | LongMed: {long_med * 100:.2f}% | "
        f"Ratio: {compression_ratio:.2f} (Threshold: <= {max_ratio:.2f})"
    )

    return CompressionMetrics(
        is_compressed=is_compressed,
        short_range_median=round(short_med, 4),
        long_range_median=round(long_med, 4),
        compression_ratio=round(compression_ratio, 3),
        score=score,
        details=details,
    )
