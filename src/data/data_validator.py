"""Rigorous OHLCV data validation and sanitization for MEXC market data.
Enforces strict time continuity, duplicate detection, forming candle exclusion, and OHLC financial logic.
"""

from __future__ import annotations
import time
from typing import Tuple, Optional
import numpy as np
import pandas as pd
from pydantic import BaseModel
from src.logger import logger


class DataValidationError(Exception):
    """Raised when market data fails structural or financial integrity checks."""
    pass


class ValidationResult(BaseModel):
    valid: bool
    reason: Optional[str] = None
    candles_count: int = 0


TIMEFRAME_MS = {
    "1m": 60 * 1000,
    "5m": 5 * 60 * 1000,
    "15m": 15 * 60 * 1000,
    "30m": 30 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "1d": 24 * 60 * 60 * 1000,
}


class DataValidator:
    """Validates raw OHLCV datasets to prevent garbage data and look-ahead bias."""

    @staticmethod
    def validate_time_continuity(
        df: pd.DataFrame,
        timeframe: str = "15m",
        max_allowed_gaps: int = 0,
    ) -> ValidationResult:
        """Validates that candles have continuous timestamps without missing bars."""
        if df is None or len(df) < 2:
            return ValidationResult(valid=False, reason="Insufficient candles for continuity check")

        expected_delta_ms = TIMEFRAME_MS.get(timeframe)
        if not expected_delta_ms:
            return ValidationResult(valid=False, reason=f"Unsupported timeframe: {timeframe}")

        actual_deltas = df["timestamp"].diff().dropna()

        # Reject negative or zero deltas immediately
        if (actual_deltas <= 0).any():
            return ValidationResult(valid=False, reason="Non-monotonic or duplicate timestamps in series")

        # Check for gap violations (delta != expected_delta_ms)
        gap_mask = actual_deltas != expected_delta_ms
        gap_count = int(gap_mask.sum())

        if gap_count > max_allowed_gaps:
            first_gap_idx = gap_mask.idxmax()
            return ValidationResult(
                valid=False,
                reason=f"missing_candles: {gap_count} gaps detected in {timeframe} data (first at idx {first_gap_idx})",
                candles_count=len(df),
            )

        return ValidationResult(valid=True, candles_count=len(df))

    @classmethod
    def validate_and_clean_ohlcv(
        cls,
        df: pd.DataFrame,
        timeframe: str = "15m",
        min_candles: int = 200,
        drop_forming_candle: bool = True,
        current_time_ms: Optional[int] = None,
        allow_gaps: bool = False,
    ) -> Tuple[bool, Optional[pd.DataFrame], Optional[str]]:
        """Validates OHLCV DataFrame integrity according to strict quantitative rules.

        Returns:
            (is_valid, cleaned_df, error_reason)
        """
        if df is None or df.empty:
            return False, None, "Empty or None DataFrame received"

        required_cols = ["timestamp", "open", "high", "low", "close", "volume"]
        missing_cols = [c for c in required_cols if c not in df.columns]
        if missing_cols:
            return False, None, f"Missing required OHLCV columns: {missing_cols}"

        # Work on a copy to avoid mutating caller data
        data = df.copy()

        # Coerce numeric types
        for col in ["timestamp", "open", "high", "low", "close", "volume"]:
            data[col] = pd.to_numeric(data[col], errors="coerce")

        # 1. Check for NaN or infinite values
        if data[required_cols].isna().any().any():
            return False, None, "Dataset contains NaN values"
        if np.isinf(data[required_cols].to_numpy()).any():
            return False, None, "Dataset contains Infinite values"

        # 2. Duplicate detection: MUST REJECT if duplicates exist rather than silently masking flaws
        if data["timestamp"].duplicated().any():
            dup_count = int(data["timestamp"].duplicated().sum())
            return False, None, f"duplicate_candles: Data contains {dup_count} duplicate timestamps"

        # 3. Check timestamp ordering
        if not data["timestamp"].is_monotonic_increasing:
            data = data.sort_values("timestamp").reset_index(drop=True)
            if not data["timestamp"].is_monotonic_increasing:
                return False, None, "Timestamps cannot be ordered monotonically"

        # 4. Filter zero or negative prices
        price_cols = ["open", "high", "low", "close"]
        if (data[price_cols] <= 0).any().any():
            return False, None, "Price columns contain zero or negative values"

        # Volume must be non-negative
        if (data["volume"] < 0).any():
            return False, None, "Volume column contains negative values"

        # 5. OHLC Consistency checks:
        high_invalid = (
            (data["high"] < data["low"]) |
            (data["high"] < data["open"]) |
            (data["high"] < data["close"])
        )
        if high_invalid.any():
            return False, None, f"OHLC consistency violated: High < Open/Close/Low in {high_invalid.sum()} candles"

        low_invalid = (
            (data["low"] > data["open"]) |
            (data["low"] > data["close"])
        )
        if low_invalid.any():
            return False, None, f"OHLC consistency violated: Low > Open/Close in {low_invalid.sum()} candles"

        # 6. Drop uncompleted currently forming candle to prevent look-ahead bias
        if drop_forming_candle:
            now_ms = current_time_ms if current_time_ms is not None else int(time.time() * 1000)
            tf_duration = TIMEFRAME_MS.get(timeframe, 15 * 60 * 1000)
            last_ts = int(data["timestamp"].iloc[-1])

            # If last candle's open timestamp + timeframe duration > now, it has not closed yet!
            if (last_ts + tf_duration) > now_ms:
                data = data.iloc[:-1].reset_index(drop=True)

        # 7. Time continuity check (reject missing candles before count check)
        if not allow_gaps:
            cont_res = cls.validate_time_continuity(data, timeframe=timeframe, max_allowed_gaps=0)
            if not cont_res.valid:
                return False, None, cont_res.reason

        # 8. Check minimum candle count after dropping forming candle
        if len(data) < min_candles:
            return False, None, f"Insufficient closed candles: {len(data)} < required {min_candles}"

        return True, data, None
