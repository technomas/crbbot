"""Focused development-set ablation and parameter sensitivity.

Runs only on an early slice of the development (training) period, never on the
holdout. This is a reduced compute-budget study; it does not tune parameters on
the out-of-sample period.

Usage:
  python tools/run_research.py --history data/history --out reports/research_results.json \
      --symbols 5 --days 45 --workers 2
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner.backtest import (  # noqa: E402
    clone_config, compute_metrics, load_dataset, run_backtest, signal_event_metrics,
)
from scanner.config import load_config  # noqa: E402

DAY_MS = 86_400_000


def _zero_weight(cfg, factor: str) -> dict:
    weights = copy.deepcopy(cfg.get("scoring.base_weights"))
    weights[factor] = 0.0
    total = sum(float(v) for v in weights.values())
    weights = {k: float(v) / total for k, v in weights.items()}
    return {"scoring.base_weights": weights}


def _variants(cfg) -> dict[str, dict]:
    return {
        "ablate_structure": _zero_weight(cfg, "structure"),
        "ablate_accumulation": _zero_weight(cfg, "accumulation"),
        "ablate_volume": _zero_weight(cfg, "volume"),
        "ablate_relative_strength": _zero_weight(cfg, "relative_strength"),
        "ablate_momentum": _zero_weight(cfg, "momentum"),
        "sensitivity_min_rvol_breakout_1.2": {"strategy.min_rvol_breakout": 1.2},
        "sensitivity_min_rvol_breakout_2.0": {"strategy.min_rvol_breakout": 2.0},
        "sensitivity_min_rr_net_buy_2.0": {"risk.min_rr_net_buy": 2.0},
    }


def _worker(payload: dict) -> dict:
    cfg = load_config(payload["settings"])
    cfg = clone_config(cfg, payload["overrides"])
    meta, data, benchmarks = load_dataset(payload["history"])
    subset = {s: data[s] for s in payload["symbols"] if s in data}
    t0 = time.time()
    result = run_backtest(subset, benchmarks, cfg, meta, system="new",
                          eval_start_ms=payload["eval_start_ms"], eval_end_ms=payload["eval_end_ms"])
    trades = result["trades"]
    return {
        "name": payload["name"], "runtime_seconds": round(time.time() - t0, 2),
        "metrics": compute_metrics(trades),
        "signal_events": signal_event_metrics(result["signal_events"]),
        "trades": len(trades), "buy_signals": result["diagnostics"]["buy_signals"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Development-set ablation and sensitivity")
    parser.add_argument("--history", default="data/history")
    parser.add_argument("--settings", default="config/settings.json")
    parser.add_argument("--out", default="reports/research_results.json")
    parser.add_argument("--symbols", type=int, default=5)
    parser.add_argument("--days", type=int, default=45)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)

    cfg = load_config(args.settings)
    meta, data, _ = load_dataset(args.history)
    eval_start = int(meta["eval_start_ms"])
    split_ts = int(meta["end_ms"]) - 45 * DAY_MS
    eval_end = min(eval_start + args.days * DAY_MS, split_ts)
    symbols = list(data)[: args.symbols]
    variants = _variants(cfg)
    baseline = {
        "name": "baseline_dev_subsample", "overrides": {},
        "history": args.history, "settings": args.settings, "symbols": symbols,
        "eval_start_ms": eval_start, "eval_end_ms": eval_end,
    }
    payloads = [baseline] + [{
        "name": name, "overrides": overrides, "history": args.history, "settings": args.settings,
        "symbols": symbols, "eval_start_ms": eval_start, "eval_end_ms": eval_end,
    } for name, overrides in variants.items()]
    results = []
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(_worker, p): p["name"] for p in payloads}
        for future in as_completed(futures):
            res = future.result()
            results.append(res)
            print(f"[RESEARCH] {res['name']}: trades={res['trades']} buys={res['buy_signals']} "
                  f"win={res['metrics'].get('win_rate_pct')} exp={res['metrics'].get('expectancy_pct')}", flush=True)
    results.sort(key=lambda r: r["name"])
    out = {
        "scope": {
            "purpose": "development-set ablation and one-at-a-time parameter sensitivity; NOT used for out-of-sample tuning",
            "symbols": symbols, "days": args.days, "eval_start_ms": eval_start, "eval_end_ms": eval_end,
            "split_ts": split_ts,
            "note": "Ablation zeroes a factor's score weight but keeps stage rules unchanged; it isolates score contribution, not the full strategy role.",
        },
        "results": results,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"[DONE] wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
