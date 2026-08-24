"""Utilities for using closed candles only (no lookahead bias)."""

from datetime import datetime, timezone
from typing import Dict, List

TIMEFRAME_MS: Dict[str, int] = {
    "15m": 15 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
    "1d": 24 * 60 * 60 * 1000,
    "1W": 7 * 24 * 60 * 60 * 1000,
}


def candle_is_closed(timestamp_ms: int, timeframe: str, now_ms: int | None = None) -> bool:
    duration = TIMEFRAME_MS.get(timeframe)
    if duration is None:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    if now_ms is None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return int(timestamp_ms) + duration <= now_ms


def drop_incomplete_last_candle(klines: List[List], timeframe: str, now_ms: int | None = None) -> List[List]:
    """Return a copy containing closed candles only."""
    if not klines:
        return []
    result = list(klines)
    try:
        last_ts = int(result[-1][0])
        if not candle_is_closed(last_ts, timeframe, now_ms):
            result.pop()
    except (TypeError, ValueError, IndexError):
        # Invalid timestamps are handled by the validator; do not silently
        # reinterpret them as closed candles.
        result.pop()
    return result


def sanitize_klines(klines_by_tf: Dict[str, List[List]], now_ms: int | None = None) -> Dict[str, List[List]]:
    return {
        tf: drop_incomplete_last_candle(candles, tf, now_ms)
        for tf, candles in klines_by_tf.items()
    }
