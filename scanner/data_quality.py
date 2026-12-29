"""Candle validation and point-in-time data quality checks."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from scanner.config import Config
from scanner.exchange import bar_close_ms, tf_ms

OHLCV_COLS = ["ts", "open", "high", "low", "close", "volume", "quote_volume", "close_time"]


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


def clean_ohlcv(df: pd.DataFrame | None, tf: str) -> tuple[pd.DataFrame, int]:
    """Normalise dtypes, drop invalid rows, de-duplicate, and sort. No gap filling."""
    if df is None or df.empty:
        return pd.DataFrame(columns=OHLCV_COLS), 0
    out = df.copy()
    for col in ("ts", "open", "high", "low", "close", "volume", "quote_volume", "close_time"):
        if col not in out.columns:
            if col == "quote_volume":
                out[col] = out["volume"] * (out["high"] + out["low"] + out["close"]) / 3.0
            elif col == "close_time":
                out[col] = out["ts"] + tf_ms(tf) - 1
            else:
                return pd.DataFrame(columns=OHLCV_COLS), len(out)
        out[col] = pd.to_numeric(out[col], errors="coerce")
    n0 = len(out)
    out = out.replace([np.inf, -np.inf], np.nan).dropna(subset=OHLCV_COLS)
    o, h, l, c, v, qv, ts = (out[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume", "quote_volume", "ts"))
    step = tf_ms(tf)
    valid = ((o > 0) & (h > 0) & (l > 0) & (c > 0) & (v >= 0) & (qv >= 0)
             & (h >= np.maximum.reduce([o, l, c])) & (l <= np.minimum.reduce([o, h, c]))
             & (ts >= 0) & (np.mod(ts, step) == 0))
    out = out.loc[valid].copy()
    out["ts"] = out["ts"].astype("int64")
    out["close_time"] = out["close_time"].astype("int64")
    out = out.drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)
    dropped = int(n0 - len(out))
    out.attrs["dropped_rows"] = dropped
    return out, dropped


def expected_last_open(now_ms: int, tf: str) -> int:
    step = tf_ms(tf)
    return int((now_ms // step) * step) - step


def assess(df: pd.DataFrame, tf: str, now_ms: int, cfg: Config, *,
           is_trigger_tf: bool = False, tail_only: bool = False) -> Quality:
    """Check data admissibility. In tail mode only the recent window is checked."""
    q = Quality(ok=False)
    if df is None or df.empty:
        q.reasons.append("empty candle set")
        return q

    step = tf_ms(tf)
    d = df
    if tail_only:
        min_bars = cfg.integer(f"quality.min_bars.{tf}")
        window = max(min_bars, 260 if tf == "1h" else min_bars)
        d = df.tail(window).reset_index(drop=True)
    ts = d["ts"].to_numpy(dtype=np.int64)
    q.n_bars = int(len(ts))
    q.first_ts, q.last_ts = int(ts[0]), int(ts[-1])
    q.dropped_rows = int(df.attrs.get("dropped_rows", 0))
    q.history_hours = float((ts[-1] - ts[0] + step) / 3_600_000.0)
    dropped_ratio = q.dropped_rows / max(1, q.n_bars + q.dropped_rows)
    max_dropped_ratio = cfg.num("quality.max_dropped_ratio")
    if dropped_ratio > max_dropped_ratio:
        q.reasons.append(
            f"dropped-row ratio {dropped_ratio:.3f} > {max_dropped_ratio:.3f}"
        )

    if np.any(np.diff(ts) <= 0):
        q.reasons.append("timestamps not strictly increasing")
    if np.any(ts % step != 0):
        q.reasons.append("timestamps not aligned to timeframe grid")

    expected = int((ts[-1] - ts[0]) // step) + 1
    q.gap_bars = max(0, expected - q.n_bars)
    max_gaps = cfg.integer(f"quality.max_gap_bars.{tf}")
    if q.gap_bars > max_gaps:
        q.reasons.append(f"missing candles: {q.gap_bars} > {max_gaps}")

    min_bars = cfg.integer(f"quality.min_bars.{tf}")
    if q.n_bars < min_bars:
        q.reasons.append(f"insufficient bars: {q.n_bars} < {min_bars}")

    max_stale = cfg.integer(f"quality.max_stale_bars.{tf}")
    q.stale_bars = int(max(0, (expected_last_open(now_ms, tf) - ts[-1]) // step))
    if q.stale_bars > max_stale:
        q.reasons.append(f"stale data: {q.stale_bars} bars behind > {max_stale}")

    vol = d["volume"].to_numpy(dtype=float)
    q.zero_volume_ratio = float((vol <= 0).mean())
    if q.zero_volume_ratio > cfg.num("quality.max_zero_volume_ratio"):
        q.reasons.append(f"zero-volume ratio {q.zero_volume_ratio:.3f} > {cfg.num('quality.max_zero_volume_ratio')}")

    o = d["open"].to_numpy(float)
    h = d["high"].to_numpy(float)
    l = d["low"].to_numpy(float)
    c = d["close"].to_numpy(float)
    if (np.min(np.stack([o, h, l, c])) <= 0 or np.any(h < l)
            or np.any(h < np.maximum(o, c)) or np.any(l > np.minimum(o, c))):
        q.reasons.append("OHLC integrity violation")

    # Any candle whose close time is still in the future is not admissible.
    if q.last_ts is not None and bar_close_ms(q.last_ts, tf) > now_ms:
        q.reasons.append("unclosed candle present")

    if is_trigger_tf and not tail_only:
        min_hist = cfg.integer("quality.min_history_hours")
        if q.history_hours < min_hist:
            q.reasons.append(f"listing history too short: {q.history_hours:.0f}h < {min_hist}h")

    q.ok = not q.reasons
    return q
