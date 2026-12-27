"""Download genuine MEXC Spot candles for reproducible historical research.

Usage:
  python tools/fetch_history.py --days 240 --warmup-days 135 --top 16

Only public market-data endpoints are used. Existing CSV files are reused when
they cover the requested window unless --force is given.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scanner.config import load_config  # noqa: E402
from scanner.exchange import MEXCClient, OHLCV_COLS, tf_ms  # noqa: E402
from scanner.universe import build_universe  # noqa: E402

DAY_MS = 86_400_000


def _path(out: Path, symbol: str, tf: str) -> Path:
    return out / f"{symbol.replace('/', '_')}_{tf}.csv"


def _load_cover(path: Path) -> tuple[pd.DataFrame | None, int | None, int | None]:
    if not path.is_file():
        return None, None, None
    try:
        df = pd.read_csv(path)
        if df.empty or "ts" not in df.columns:
            return None, None, None
        return df, int(df["ts"].min()), int(df["ts"].max())
    except Exception:
        return None, None, None


def fetch_one(client: MEXCClient, out: Path, symbol: str, tf: str, start_ms: int, end_ms: int,
              *, force: bool = False) -> dict:
    path = _path(out, symbol, tf)
    step = tf_ms(tf)
    existing, min_ts, max_ts = _load_cover(path)
    needed_start = int(start_ms // step * step)
    needed_end = int(end_ms // step * step)
    if (not force and existing is not None and min_ts is not None and max_ts is not None
            and min_ts <= needed_start + step and max_ts >= needed_end - step):
        return {"symbol": symbol, "tf": tf, "rows": len(existing), "cached": True,
                "first_ts": min_ts, "last_ts": max_ts}
    df = client.history(symbol, tf, needed_start, end_ms, max_pages=120)
    if df.empty:
        return {"symbol": symbol, "tf": tf, "rows": 0, "cached": False, "error": "empty"}
    df = df[OHLCV_COLS].drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    df.to_csv(path, index=False)
    return {"symbol": symbol, "tf": tf, "rows": len(df), "cached": False,
            "first_ts": int(df["ts"].iloc[0]), "last_ts": int(df["ts"].iloc[-1])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch MEXC history for backtesting")
    parser.add_argument("--days", type=int, default=240)
    parser.add_argument("--warmup-days", type=int, default=135)
    parser.add_argument("--top", type=int, default=16, help="Number of top USDT pairs by 24h quote volume")
    parser.add_argument("--symbols", default="", help="Explicit comma-separated symbols (overrides --top)")
    parser.add_argument("--out", default="data/history")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--settings", default="config/settings.json")
    args = parser.parse_args(argv)

    cfg = load_config(args.settings)
    client = MEXCClient(cfg)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    now_ms = client.now_ms
    end_ms = int(now_ms // DAY_MS * DAY_MS)  # last fully elapsed UTC day boundary
    start_ms = end_ms - args.days * DAY_MS
    eval_start_ms = start_ms + args.warmup_days * DAY_MS
    # Need 1d >= 120 bars before evaluation; 4h >= 180; 1h >= 260; 15m >= 200.
    tf_starts = {
        "1d": start_ms,
        "4h": start_ms,
        "1h": eval_start_ms - 20 * DAY_MS,
        "15m": eval_start_ms - 4 * DAY_MS,
    }

    explicit = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if explicit:
        symbols = explicit
        universe_meta = {"source": "explicit", "symbols": symbols}
    else:
        tickers = client.tickers()
        info = None
        try:
            info = client.exchange_info()
        except Exception as exc:
            print(f"[WARN] exchangeInfo unavailable: {type(exc).__name__}")
        pairs, rejected = build_universe(tickers, cfg, info, max_symbols=args.top)
        symbols = [p.symbol for p in pairs]
        universe_meta = {
            "source": "top_quote_volume_snapshot", "selected_at_ms": now_ms,
            "symbols": symbols, "quote_volume_24h": {p.symbol: p.quote_volume_24h for p in pairs},
            "rejected_counts": rejected,
        }
        print(f"[UNIVERSE] selected {len(symbols)}: {', '.join(symbols)}")

    # Benchmarks are always downloaded.
    fetch_symbols = list(dict.fromkeys(symbols + [cfg.text("regime.benchmark_symbol"), cfg.text("regime.secondary_symbol")]))
    results = []
    for symbol in fetch_symbols:
        for tf, tf_start in tf_starts.items():
            if tf == "15m" and symbol in (cfg.text("regime.benchmark_symbol"), cfg.text("regime.secondary_symbol")):
                continue
            try:
                res = fetch_one(client, out, symbol, tf, tf_start, end_ms, force=args.force)
            except Exception as exc:
                res = {"symbol": symbol, "tf": tf, "rows": 0, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
            results.append(res)
            print(f"[FETCH] {symbol:12s} {tf:3s} rows={res.get('rows', 0):5d} cached={res.get('cached', False)} {res.get('error', '')}", flush=True)
            if res.get("error"):
                time.sleep(1.0)

    meta = {
        "fetched_at_ms": client.now_ms, "now_ms": now_ms, "start_ms": start_ms, "end_ms": end_ms,
        "eval_start_ms": eval_start_ms, "days": args.days, "warmup_days": args.warmup_days,
        "tf_starts": tf_starts, "universe": universe_meta, "files": results,
        "benchmark_symbol": cfg.text("regime.benchmark_symbol"),
        "secondary_symbol": cfg.text("regime.secondary_symbol"),
    }
    (out / "dataset_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    ok = [r for r in results if not r.get("error")]
    print(f"[DONE] files={len(ok)}/{len(results)} out={out}")
    return 0 if len(ok) == len(results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
