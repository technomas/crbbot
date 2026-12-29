"""Run the new strategy and the original strategy on the same MEXC history dataset.

Usage:
  python tools/run_backtest.py --history data/history --out reports --oos-days 45 --workers 2

Systems are merged into reports/backtest_results.json, so each system can be run
in a separate command if desired (--systems new / --systems legacy).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner.backtest import (  # noqa: E402
    breakdown, compute_metrics, load_dataset, monte_carlo, run_backtest,
    signal_event_metrics, trades_to_frame, walk_forward,
)
from scanner.config import load_config  # noqa: E402

DAY_MS = 86_400_000


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _clean_json(obj):
    if isinstance(obj, dict):
        return {str(k): _clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean_json(v) for v in obj]
    if isinstance(obj, float):
        if obj != obj or obj in (float("inf"), float("-inf")):
            return None
        return obj
    return obj


def _worker(payload: dict) -> dict:
    """Run one symbol chunk in a separate process (data is loaded inside the child)."""
    system = payload["system"]
    symbols = payload["symbols"]
    history = payload["history"]
    settings = payload["settings"]
    eval_start_ms = payload["eval_start_ms"]
    eval_end_ms = payload["eval_end_ms"]
    cfg = load_config(settings)
    meta, data, benchmarks = load_dataset(history)
    subset = {s: data[s] for s in symbols if s in data}
    result = run_backtest(subset, benchmarks, cfg, meta, system=system,
                          eval_start_ms=eval_start_ms, eval_end_ms=eval_end_ms)
    return {
        "symbols": symbols,
        "trades": [t.__dict__ for t in result["trades"]],
        "signal_events": result["signal_events"],
        "diagnostics": result["diagnostics"],
    }


def _run_system(system: str, args, cfg, meta, symbols: list[str], eval_start: int, eval_end: int) -> dict:
    t0 = time.time()
    if args.workers > 1 and len(symbols) > 1:
        n = min(args.workers, len(symbols))
        chunks = [symbols[i::n] for i in range(n)]
        payloads = [{
            "system": system, "symbols": chunk, "history": args.history,
            "settings": args.settings, "eval_start_ms": eval_start, "eval_end_ms": eval_end,
        } for chunk in chunks]
        with ProcessPoolExecutor(max_workers=n) as pool:
            parts = list(pool.map(_worker, payloads))
        from scanner.backtest import BacktestTrade
        trades = [BacktestTrade(**row) for part in parts for row in part["trades"]]
        events = [e for part in parts for e in part["signal_events"]]
        diagnostics: dict = {"symbols": [], "evaluations": 0, "quality_skips": 0, "stages": {}, "actions": {}, "buy_signals": 0}
        for part in parts:
            d = part["diagnostics"]
            diagnostics["symbols"].extend(d["symbols"])
            for k in ("evaluations", "quality_skips", "buy_signals"):
                diagnostics[k] += d[k]
            for k in ("stages", "actions"):
                for name, value in d[k].items():
                    diagnostics[k][name] = diagnostics[k].get(name, 0) + value
        diagnostics["universe_used"] = symbols
        result = {"trades": trades, "signal_events": events, "diagnostics": diagnostics}
    else:
        meta, data, benchmarks = load_dataset(args.history)
        subset = {s: data[s] for s in symbols if s in data}
        result = run_backtest(subset, benchmarks, cfg, meta, system=system, eval_start_ms=eval_start, eval_end_ms=eval_end)
    return result, round(time.time() - t0, 2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest new and legacy systems on stored MEXC candles")
    parser.add_argument("--history", default="data/history")
    parser.add_argument("--out", default="reports")
    parser.add_argument("--settings", default="config/settings.json")
    parser.add_argument("--oos-days", type=int, default=45)
    parser.add_argument("--systems", default="new,legacy")
    parser.add_argument("--max-symbols", type=int, default=0)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)

    cfg = load_config(args.settings)
    meta, data, benchmarks = load_dataset(args.history)
    symbols = list(data)[: args.max_symbols] if args.max_symbols > 0 else list(data)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    eval_start = int(meta["eval_start_ms"])
    eval_end = int(meta["end_ms"])
    split_ts = eval_end - args.oos_days * DAY_MS
    print(f"[DATA] symbols={symbols} eval_start={_iso(eval_start)} split={_iso(split_ts)} end={_iso(eval_end)}", flush=True)

    results_path = out / "backtest_results.json"
    existing = {}
    if results_path.is_file() and args.systems != "new,legacy":
        try:
            existing = json.loads(results_path.read_text(encoding="utf-8")).get("systems", {})
        except Exception:
            existing = {}
    results = {
        "meta": {
            "eval_start_ms": eval_start, "split_ts": split_ts, "end_ms": eval_end,
            "oos_days": args.oos_days, "universe": symbols,
            "universe_source": meta.get("universe", {}).get("source"),
            "survivorship_note": "Universe is a current top-volume snapshot; delisted symbols are not included.",
            "costs": {"fee_pct_per_side": cfg.num("risk.fee_pct"), "slippage_pct_per_side": cfg.num("risk.slippage_pct")},
            "horizon_hours": cfg.integer("risk.backtest_horizon_hours"),
        },
        "systems": dict(existing),
    }
    for system in [s.strip() for s in args.systems.split(",") if s.strip()]:
        print(f"[RUN] {system} workers={args.workers} ...", flush=True)
        result, runtime = _run_system(system, args, cfg, meta, symbols, eval_start, eval_end)
        trades = result["trades"]
        events = result["signal_events"]
        full = compute_metrics(trades)
        train = compute_metrics([t for t in trades if t.signal_ts < split_ts])
        oos = compute_metrics([t for t in trades if t.signal_ts >= split_ts])
        wf = walk_forward(trades, split_ts, eval_end, n_windows=3)
        mc = monte_carlo([t for t in trades if t.signal_ts >= split_ts], n_sims=3000, seed=42)
        sys_result = {
            "runtime_seconds": runtime,
            "diagnostics": result["diagnostics"],
            "metrics_full": full, "metrics_train": train, "metrics_oos": oos,
            "walk_forward_oos": wf, "monte_carlo_oos": mc,
            "by_stage": breakdown(trades, "stage"), "by_grade": breakdown(trades, "grade"),
            "by_regime": breakdown(trades, "regime"), "by_symbol": breakdown(trades, "symbol"),
            "signal_events_full": signal_event_metrics(events),
            "signal_events_train": signal_event_metrics([e for e in events if e["ts"] < split_ts]),
            "signal_events_oos": signal_event_metrics([e for e in events if e["ts"] >= split_ts]),
        }
        results["systems"][system] = sys_result
        trades_to_frame(trades).to_csv(out / f"backtest_{system}_trades.csv", index=False)
        pd.DataFrame(events).to_csv(out / f"backtest_{system}_signals.csv", index=False)
        results_path.write_text(json.dumps(_clean_json(results), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[DONE] {system} runtime={runtime}s trades={len(trades)} "
              f"win={full.get('win_rate_pct')} exp={full.get('expectancy_pct')} oos_trades={oos['trades']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
