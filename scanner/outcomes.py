"""Forward outcome tracking for sent live signals (not a backtest)."""

from __future__ import annotations

import json
from typing import Any

from scanner.config import Config
from scanner.exchange import MEXCClient, tf_ms
from scanner.state import StateStore


def _update_one(client: MEXCClient, store: StateStore, cfg: Config, signal: dict[str, Any], now_ms: int) -> int:
    invalidation = signal.get("invalidation")
    targets = json.loads(signal.get("targets") or "{}")
    tp1 = targets.get("TP1")
    if not invalidation or not tp1:
        return 0
    stop, target = float(invalidation), float(tp1)
    candle_ts = int(signal["candle_ts"])
    step = tf_ms("1h")
    start = candle_ts + step  # first candle after the signal candle
    if start + step > now_ms:
        return 0
    df = client.history(signal["symbol"], "1h", start, now_ms, max_pages=4)
    if df.empty:
        return 0
    fee = cfg.num("risk.fee_pct") / 100.0
    slip = cfg.num("risk.slippage_pct") / 100.0
    updated = 0
    for horizon in cfg.get("state.outcome_horizons_hours", [24, 72, 168]):
        horizon = int(horizon)
        if store.has_outcome(int(signal["id"]), horizon):
            continue
        # Entry is the open of the first 1H bar after the signal candle.
        # The horizon covers `horizon` bars from that entry bar.
        end_ms = candle_ts + (horizon + 1) * 3_600_000
        window = df[df["ts"] < end_ms]
        if len(window) < horizon and now_ms < end_ms:
            continue
        bars = window.head(horizon)
        if bars.empty:
            continue
        fill = float(bars["open"].iloc[0]) * (1.0 + slip)
        entry_cost = fill * (1.0 + fee)
        if entry_cost <= 0:
            continue
        hit_target = hit_stop = False
        exit_price = float(bars["close"].iloc[-1])
        exit_reason = "HORIZON"
        exit_pos = len(bars) - 1
        for pos, (_, bar) in enumerate(bars.iterrows()):
            bar_open, high, low = float(bar["open"]), float(bar["high"]), float(bar["low"])
            # Mirror backtest order: gap at open first, then stop before target.
            if pos > 0 and bar_open <= stop:
                hit_stop = True
                exit_price, exit_reason, exit_pos = bar_open, "STOP_GAP", pos
                break
            if pos > 0 and bar_open >= target:
                hit_target = True
                exit_price, exit_reason, exit_pos = bar_open, "TARGET_GAP", pos
                break
            if low <= stop:
                hit_stop = True
                exit_price, exit_reason, exit_pos = stop, "STOP", pos
                break
            if high >= target:
                hit_target = True
                exit_price, exit_reason, exit_pos = target, "TARGET", pos
                break
        used = bars.iloc[: exit_pos + 1]
        mfe = (float(used["high"].max()) / fill - 1.0) * 100.0
        mae = (float(used["low"].min()) / fill - 1.0) * 100.0
        net_exit = exit_price * (1.0 - fee - slip)
        ret = (net_exit / entry_cost - 1.0) * 100.0
        store.save_outcome(int(signal["id"]), horizon, int(bars["ts"].iloc[-1]), exit_price, exit_reason,
                           ret, mfe, mae, hit_target, hit_stop)
        updated += 1
    return updated


def update_outcomes(client: MEXCClient, store: StateStore, cfg: Config) -> dict[str, int]:
    now = client.now_ms
    horizons = [int(h) for h in cfg.get("state.outcome_horizons_hours", [24, 72, 168])]
    signals = store.open_sent_signals(limit=60, horizons=horizons)
    updated = 0
    errors = 0
    for signal in signals:
        try:
            updated += _update_one(client, store, cfg, signal, now)
        except Exception:
            errors += 1
    return {"signals_checked": len(signals), "outcomes_updated": updated, "errors": errors}
