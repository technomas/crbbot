"""Timeframe arithmetic. All timestamps are integer UTC milliseconds.

A bar opening at T covers [T, T+tf) and is CLOSED when now >= T + tf.
MEXC reports closeTime = T + tf - 1.
"""
from __future__ import annotations

from datetime import datetime, timezone

TF_MS: dict[str, int] = {
    "1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
    "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000,
}

# MEXC Spot REST names the 60-minute interval "60m", not "1h".
MEXC_INTERVAL: dict[str, str] = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "60m", "4h": "4h", "1d": "1d",
}


def tf_ms(tf: str) -> int:
    if tf not in TF_MS:
        raise ValueError(f"Unsupported timeframe: {tf!r}")
    return TF_MS[tf]


def mexc_interval(tf: str) -> str:
    tf_ms(tf)  # validate
    return MEXC_INTERVAL[tf]


def floor_ts(ms: int, tf: str) -> int:
    step = tf_ms(tf)
    return ms - (ms % step)


def last_closed_open_ms(now_ms: int, tf: str) -> int:
    """Open time of the most recent fully closed bar."""
    return floor_ts(now_ms, tf) - tf_ms(tf)


def bar_close_ms(open_ms: int, tf: str) -> int:
    return open_ms + tf_ms(tf) - 1


def iso(ms: int | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat()
