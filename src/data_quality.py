"""Point-in-time data admissibility. Rejects instead of silently repairing."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from qscan.config import Config
from qscan.timeutil import last_closed_open_ms, tf_ms


@dataclass
class Quality:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    n_bars: int = 0
    gap_bars: int = 0
    stale_bars: int = 0
    zero_volume_ratio: float = 0.0
    history_hours: float = 0.0
    dropped_rows: int = 0
    first_ts: int | None = None
    last_ts: int | None = None

    def as_dict(self) -> dict:
        return {
            "ok": self.ok, "reasons": list(self.reasons), "n_bars": self.n_bars,
            "gap_bars": self.gap_bars, "stale_bars": self.stale_bars,
            "zero_volume_ratio": self.zero_volume_ratio, "history_hours": self.history_hours,
            "dropped_rows": self.dropped_rows, "first_ts": self.first_ts, "last_ts": self.last_ts,
        }


def assess(df: pd.DataFrame, tf: str, now_ms: int, cfg: Config, *, is_signal_tf: bool) -> Quality:
    q = Quality(ok=False)
    if df is None or df.empty:
        q.reasons.append("empty candle set")
        return q

    step = tf_ms(tf)
    ts = df["ts"].to_numpy(dtype=np.int64)
    q.n_bars = int(len(ts))
    q.first_ts, q.last_ts = int(ts[0]), int(ts[-1])
    q.dropped_rows = int(df.attrs.get("dropped_rows", 0))
    q.history_hours = float((ts[-1] - ts[0]) / 3_600_000.0)

    if np.any(np.diff(ts) <= 0):
        q.reasons.append("timestamps not strictly increasing")
    if np.any(ts % step != 0):
        q.reasons.append("timestamps not aligned to timeframe grid")

    expected = int((ts[-1] - ts[0]) // step) + 1
    q.gap_bars = max(0, expected - q.n_bars)
    max_gaps = cfg.int("quality.max_gap_bars")
    if q.gap_bars > max_gaps:
        q.reasons.append(f"missing candles: {q.gap_bars} > {max_gaps}")

    min_bars = cfg.int("quality.min_bars_1h" if is_signal_tf else "quality.min_bars_4h")
    if q.n_bars < min_bars:
        q.reasons.append(f"insufficient bars: {q.n_bars} < {min_bars}")

    expected_last = last_closed_open_ms(now_ms, tf)
    q.stale_bars = int(max(0, (expected_last - ts[-1]) // step))
    max_stale = cfg.int("quality.max_stale_bars")
    if q.stale_bars > max_stale:
        q.reasons.append(f"stale data: {q.stale_bars} bars behind > {max_stale}")

    vol = df["volume"].to_numpy(dtype=float)
    q.zero_volume_ratio = float((vol <= 0).mean())
    max_zero = cfg.num("quality.max_zero_volume_ratio")
    if q.zero_volume_ratio > max_zero:
        q.reasons.append(f"zero-volume ratio {q.zero_volume_ratio:.3f} > {max_zero}")

    o = df["open"].to_numpy(float); h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float);  c = df["close"].to_numpy(float)
    if (np.min(np.stack([o, h, l, c])) <= 0 or np.any(h < l)
            or np.any(h < np.maximum(o, c)) or np.any(l > np.minimum(o, c))):
        q.reasons.append("OHLC integrity violation")

    if is_signal_tf:
        min_hist = cfg.int("quality.min_history_hours")
        if q.history_hours < min_hist:
            q.reasons.append(f"listing history too short: {q.history_hours:.0f}h < {min_hist}h")

    q.ok = not q.reasons
    return q
