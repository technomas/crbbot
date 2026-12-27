"""Forward outcome tracking for sent live signals (not a backtest)."""

from __future__ import annotations

import json
from typing import Any

from scanner.config import Config
from scanner.exchange import MEXCClient, tf_ms
from scanner.state import StateStore


def _update_one(client: MEXCClient, store: StateStore, cfg: Config, signal: dict[str, Any], now_ms: int) -> int:
    entry = signal.get("entry")
    invalidation = signal.get("invalidation")
    targets = json.loads(signal.get("targets") or "{}")
    tp1 = targets.get("TP1")
    if not entry or not invalidation or not tp1:
        return 0
    candle_ts = int(signal["candle_ts"])
    step = tf_ms("1h")
    start = candle_ts + step  # first candle after the signal candle
    if start + step > now_ms:
        return 0
    df = client.history(signal["symbol"], "1h", start, now_ms, max_pages=4)
    if df.empty:
        return 0
    updated = 0
    for horizon in cfg.get("state.outcome_horizons_hours", [24, 72, 168]):
        horizon = int(horizon)
        if store.has_outcome(int(signal["id"]), horizon):
            continue
        end_ms = candle_ts + horizon * 3_600_000
        window = df[df["ts"] < end_ms]
        # Need either a full horizon of candles or enough data to know the horizon elapsed.
        if len(window) < horizon and now_ms < end_ms:
            continue
        bars = window.head(horizon)
        if bars.empty:
            continue
        hit_target = hit_stop = False
        exit_price = float(bars["close"].iloc[-1])
        exit_reason = "HORIZON"
        for _, bar in bars.iterrows():
            low, high = float(bar["low"]), float(bar["high"])
            if low <= invalidation:
                hit_stop = True
                exit_price, exit_reason = float(invalidation), "STOP"
                break
            if high >= tp1:
                hit_target = True
                exit_price, exit_reason = float(tp1), "TARGET"
                break
        mfe = (float(bars["high"].max()) / entry - 1.0) * 100.0
        mae = (float(bars["low"].min()) / entry - 1.0) * 100.0
        ret = (exit_price / entry - 1.0) * 100.0
        store.save_outcome(int(signal["id"]), horizon, int(bars["ts"].iloc[-1]), exit_price, exit_reason,
                           ret, mfe, mae, hit_target, hit_stop)
        updated += 1
    return updated


def update_outcomes(client: MEXCClient, store: StateStore, cfg: Config) -> dict[str, int]:
    now = client.now_ms
    signals = store.open_sent_signals(limit=60)
    updated = 0
    errors = 0
    for signal in signals:
        try:
            updated += _update_one(client, store, cfg, signal, now)
        except Exception:
            errors += 1
    return {"signals_checked": len(signals), "outcomes_updated": updated, "errors": errors}
