"""Causality and point-in-time tests for the multi-timeframe feature engine."""

from __future__ import annotations

import numpy as np
import pandas as pd

from scanner.config import load_config
from scanner.exchange import tf_ms
from scanner.features import FeatureEngine


def _grid_frames(asof_ms: int, seed: int = 1) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    specs = {"1d": 140, "4h": 220, "1h": 520, "15m": 420, "5m": 420}
    frames: dict[str, pd.DataFrame] = {}
    for tf, n in specs.items():
        step = tf_ms(tf)
        last_open = ((asof_ms + 1) // step) * step - step
        ts = np.array([last_open - (n - 1 - i) * step for i in range(n)], dtype=np.int64)
        wave = 0.04 * np.sin(np.arange(n) / 9.0) + 0.15 * np.sin(np.arange(n) / 31.0)
        drift = np.linspace(0.0, 0.08, n)
        close = 1.0 + wave + drift + rng.normal(0, 0.002, n)
        open_ = close * (1.0 + rng.normal(0, 0.001, n))
        high = np.maximum(open_, close) + rng.uniform(0.002, 0.008, n)
        low = np.minimum(open_, close) - rng.uniform(0.002, 0.008, n)
        volume = rng.uniform(80, 140, n)
        quote = volume * close
        frames[tf] = pd.DataFrame({
            "ts": ts, "open": open_, "high": high, "low": low, "close": close,
            "volume": volume, "quote_volume": quote, "close_time": ts + step - 1,
        })
    return frames


def _benchmarks(asof_ms: int) -> dict[str, dict[str, pd.DataFrame]]:
    a = _grid_frames(asof_ms, seed=2)
    b = _grid_frames(asof_ms, seed=3)
    return {"btc": {"1h": a["1h"], "4h": a["4h"]}, "eth": {"1h": b["1h"], "4h": b["4h"]}}


def _append_future(frames: dict[str, pd.DataFrame], asof_ms: int, jump: float = 5.0) -> dict[str, pd.DataFrame]:
    out = {}
    for tf, df in frames.items():
        d = df.copy()
        step = tf_ms(tf)
        last = int(d["ts"].iloc[-1])
        extra = []
        for i in range(1, 8):
            o = last + i * step
            if o > asof_ms:
                extra.append({"ts": o, "open": jump, "high": jump * 1.1, "low": jump * 0.9, "close": jump,
                              "volume": 10_000.0, "quote_volume": 10_000.0 * jump, "close_time": o + step - 1})
        if extra:
            d = pd.concat([d, pd.DataFrame(extra)], ignore_index=True)
        out[tf] = d
    return out


def test_snapshot_is_unchanged_when_future_candles_are_appended():
    cfg = load_config()
    asof = int(pd.Timestamp("2026-09-01 12:00:00", tz="UTC").timestamp() * 1000)
    frames = _grid_frames(asof)
    bench = _benchmarks(asof)
    before = FeatureEngine(frames, bench, cfg, source="backtest").snapshot(asof, symbol="TEST/USDT")
    after = FeatureEngine(_append_future(frames, asof), bench, cfg, source="backtest").snapshot(asof, symbol="TEST/USDT")
    assert before["valid"] is True and after["valid"] is True
    keys = ["close", "rvol", "rs_btc_24", "rs_btc_72", "rs_btc_168", "bias_1h", "bias_4h", "bias_15m",
            "resistance", "support", "prior_resistance", "headroom_pct", "range_contraction_ratio_4h",
            "rvol_4h", "avwap_from_swing_low", "structure_4h", "structure_1h", "runup_from_swing_pct"]
    for key in keys:
        assert before[key] == after[key], f"future leak in {key}"


def test_unclosed_candle_is_not_used():
    cfg = load_config()
    # 11:59:59.999 is the close of the 11:45 15m bar; a 12:00 bar is not closed yet.
    asof = int(pd.Timestamp("2026-09-01 11:59:59.999", tz="UTC").timestamp() * 1000)
    frames = _grid_frames(asof)
    engine = FeatureEngine(frames, _benchmarks(asof), cfg, source="live")
    idx = engine._idx("15m", asof)
    # Generic invariant: the used bar's close time is <= asof and the next bar closes later.
    assert int(engine._arrays["15m"]["close_time"][idx]) <= asof
    if idx + 1 < engine._arrays["15m"]["n"]:
        assert int(engine._arrays["15m"]["close_time"][idx + 1]) > asof


def test_relative_strength_matches_aligned_log_returns():
    cfg = load_config()
    asof = int(pd.Timestamp("2026-09-01 12:00:00", tz="UTC").timestamp() * 1000)
    frames = _grid_frames(asof)
    bench = _benchmarks(asof)
    engine = FeatureEngine(frames, bench, cfg, source="backtest")
    feat = engine.snapshot(asof, symbol="TEST/USDT")
    idx = engine._idx("1h", asof)
    a = engine._arrays["1h"]
    btc = bench["btc"]["1h"]
    m = {int(t): i for i, t in enumerate(btc["ts"])}
    j1, j0 = m[int(a["ts"][idx])], m[int(a["ts"][idx - 72])]
    expected = (np.log(a["c"][idx] / a["c"][idx - 72]) - np.log(btc["close"].iloc[j1] / btc["close"].iloc[j0])) * 100.0
    assert feat["rs_btc_72"] == pytest.approx(expected, abs=1e-9)


def test_snapshot_invalid_without_closed_1h():
    cfg = load_config()
    asof = int(pd.Timestamp("2026-09-01 12:00:00", tz="UTC").timestamp() * 1000)
    frames = _grid_frames(asof)
    frames["1h"] = frames["1h"].iloc[:-3].reset_index(drop=True)  # all now well before asof? still old
    # Remove every bar closed by asof -> no valid snapshot.
    frames["1h"] = frames["1h"][frames["1h"]["close_time"] > asof + 10**12]
    feat = FeatureEngine(frames, _benchmarks(asof), cfg, source="backtest").snapshot(asof)
    assert feat["valid"] is False


import pytest  # noqa: E402  (used by approx above)
