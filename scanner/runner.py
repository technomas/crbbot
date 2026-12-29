"""Hourly MEXC Spot scanner: read-only analysis and Telegram delivery."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from scanner.classifier import evaluate_setup
from scanner.config import Config, get_secret, load_config, load_env
from scanner.data_quality import assess, clean_ohlcv
from scanner.exchange import MEXCClient
from scanner.features import FeatureEngine
from scanner.liquidity import order_book_metrics, trade_flow_metrics
from scanner.models import Action, SetupStage
from scanner.outcomes import update_outcomes
from scanner.regime import RegimeEngine
from scanner.state import StateStore
from scanner.strategy import classify_stage
from scanner.telegram import format_signal_message, send_telegram
from scanner.universe import UniverseCandidate, build_universe

OHLCV_LIMITS = {"1d": 200, "4h": 400, "1h": 400, "15m": 260, "5m": 260}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_frames(raw: dict[str, pd.DataFrame], cfg: Config, now_ms: int) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    frames: dict[str, pd.DataFrame] = {}
    checks: dict[str, Any] = {}
    for tf, df in raw.items():
        cleaned, dropped = clean_ohlcv(df, tf)
        checks[tf] = {"dropped_clean": dropped}
        frames[tf] = cleaned
    for tf in ("1d", "4h", "1h", "15m", "5m"):
        if tf in ("15m", "5m") and tf not in frames:
            continue
        q = assess(frames.get(tf), tf, now_ms, cfg, is_trigger_tf=(tf == "1h"))
        checks.setdefault(tf, {})["quality"] = q.as_dict()
    return frames, checks


def _mandatory_quality_ok(checks: dict[str, Any]) -> bool:
    return all(bool(checks.get(tf, {}).get("quality", {}).get("ok")) for tf in ("1d", "4h", "1h"))


def _fetch_benchmarks(client: MEXCClient, cfg: Config) -> tuple[dict[str, dict[str, pd.DataFrame]], dict[str, Any]]:
    out: dict[str, dict[str, pd.DataFrame]] = {"btc": {}, "eth": {}}
    errors: dict[str, str] = {}
    symbols = {"btc": cfg.text("regime.benchmark_symbol"), "eth": cfg.text("regime.secondary_symbol")}
    for key, symbol in symbols.items():
        for tf in ("1h", "4h"):
            try:
                raw = client.klines(symbol, tf, OHLCV_LIMITS[tf])
                cleaned, _ = clean_ohlcv(raw, tf)
                out[key][tf] = cleaned
            except Exception as exc:
                errors[f"{key}_{tf}"] = type(exc).__name__
                out[key][tf] = pd.DataFrame()
    return out, errors


def _fetch_symbol_raw(client: MEXCClient, symbol: str, tfs: tuple[str, ...]) -> dict[str, pd.DataFrame]:
    raw: dict[str, pd.DataFrame] = {}
    for tf in tfs:
        raw[tf] = client.klines(symbol, tf, OHLCV_LIMITS[tf])
    return raw


def _empty_frame(tf: str) -> pd.DataFrame:
    from scanner.exchange import OHLCV_COLS
    return pd.DataFrame(columns=OHLCV_COLS)


def _live_liquidity(client: MEXCClient, symbol: str, cfg: Config) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    liquidity = None
    flow = None
    try:
        raw_book = client.depth(symbol)
        liquidity = order_book_metrics(raw_book, band_pct=1.0,
                                       probe_notional=float(cfg.raw.get("micro", {}).get("probe_notional_usd", 1000.0)))
    except Exception:
        liquidity = None
    try:
        trades = client.agg_trades(symbol)
        flow = trade_flow_metrics(trades, large_quantile=0.95, min_coverage_s=120)
    except Exception:
        flow = None
    return liquidity, flow


def _append_decision_log(cfg: Config, entry: dict[str, Any]) -> None:
    path = cfg.get("runtime.log_file", "data/decisions.jsonl")
    try:
        import os
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"[WARN] could not write decision log ({type(exc).__name__})")


def _scan_one(client: MEXCClient, symbol: str, cfg: Config, benchmarks: dict[str, dict[str, pd.DataFrame]],
              regime_engine: RegimeEngine, asof_ms: int, stats: Counter) -> tuple[Any, dict[str, Any], dict[str, Any]] | None:
    """Return (decision, feature snapshot, quality checks) for a setup candidate."""
    raw = _fetch_symbol_raw(client, symbol, ("1d", "4h", "1h"))
    frames, checks = _clean_frames(raw, cfg, asof_ms)
    if not _mandatory_quality_ok(checks):
        stats["quality_rejected"] += 1
        return None
    # Pre-screen with 1D/4H/1H before spending calls on 15m/5m/depth/aggTrades.
    pre_engine = FeatureEngine(frames, benchmarks, cfg, source="live")
    pre_feat = pre_engine.snapshot(asof_ms, symbol=symbol)
    if not pre_feat.get("valid"):
        stats["invalid_snapshot"] += 1
        return None
    pre_stage, _ = classify_stage(pre_feat, cfg)
    stats[f"pre_stage:{pre_stage.value}"] += 1
    if pre_stage in (SetupStage.NO_SETUP, SetupStage.LATE_EXTENSION, SetupStage.PUMP_RISK):
        return None

    # Candidate: fetch confirmation timeframes and microstructure.
    raw15 = _fetch_symbol_raw(client, symbol, ("15m", "5m"))
    frames.update(_clean_frames({"15m": raw15.get("15m", _empty_frame("15m")), "5m": raw15.get("5m", _empty_frame("5m"))}, cfg, asof_ms)[0])
    checks["15m"] = {"quality": assess(frames.get("15m"), "15m", asof_ms, cfg).as_dict()}
    checks["5m"] = {"quality": assess(frames.get("5m"), "5m", asof_ms, cfg).as_dict()}
    if not checks["15m"]["quality"]["ok"]:
        stats["15m_rejected"] += 1
        frames["15m"] = _empty_frame("15m")
    if not checks["5m"]["quality"]["ok"]:
        frames["5m"] = _empty_frame("5m")
    liquidity, flow = _live_liquidity(client, symbol, cfg)
    engine = FeatureEngine(frames, benchmarks, cfg, source="live")
    feat = engine.snapshot(asof_ms, symbol=symbol, liquidity=liquidity, flow=flow)
    if not feat.get("valid"):
        stats["invalid_snapshot"] += 1
        return None
    feat["ticker_spread_pct"] = None
    regime, regime_detail = regime_engine.regime_at(asof_ms)
    decision = evaluate_setup(feat, regime, cfg, symbol=symbol, regime_detail=regime_detail)
    return decision, feat, checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MEXC Spot quantitative scanner (read-only)")
    parser.add_argument("--send", action="store_true", help="Allow Telegram delivery if runtime.allow_send is true")
    parser.add_argument("--dry-run", action="store_true", help="Force dry run")
    parser.add_argument("--max-symbols", type=int, default=0, help="Limit scanned symbols (0 = configured top_n)")
    parser.add_argument("--symbols", default="", help="Comma-separated symbols (e.g. BTC/USDT,ETH/USDT)")
    parser.add_argument("--settings", default="config/settings.json")
    parser.add_argument("--db", default="", help="Override SQLite path")
    parser.add_argument("--no-outcomes", action="store_true", help="Skip forward-outcome tracking")
    args = parser.parse_args(argv)

    load_env()
    cfg = load_config(args.settings)
    token, chat_id = get_secret("TELEGRAM_BOT_TOKEN"), get_secret("TELEGRAM_CHAT_ID")
    allow_send = cfg.boolean("runtime.allow_send") and args.send and not args.dry_run
    dry_run = not allow_send
    db_path = args.db or cfg.text("state.db_path")
    store = StateStore(db_path)
    client = MEXCClient(cfg)
    began = _now_iso()
    run_id = store.start_run(began, dry_run)
    stats: Counter = Counter()
    states: Counter = Counter()
    rejections: Counter = Counter()
    buys: list[tuple[Any, dict[str, Any]]] = []
    watchlists: list[tuple[Any, dict[str, Any]]] = []
    errors = 0

    print(f"[SCANNER] start UTC={began} dry_run={dry_run} allow_send={cfg.boolean('runtime.allow_send')} flag_send={args.send}")
    print("[SCANNER] Public MEXC Spot market data only. No order execution.")
    try:
        try:
            tickers = client.tickers()
        except Exception as exc:
            print(f"[FATAL] Cannot fetch tickers: {type(exc).__name__}: {exc}")
            store.finish_run(run_id, _now_iso(), 0, 0, 0, 0, 1, {"fatal": "tickers"})
            return 1
        info = None
        try:
            info = client.exchange_info()
        except Exception as exc:
            print(f"[WARN] exchangeInfo unavailable ({type(exc).__name__}); using ticker fields only")
        stats["tickers_received"] = len(tickers)
        explicit = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        if explicit:
            pairs = []
            for symbol in explicit:
                t = tickers.get(symbol)
                if t:
                    pairs.append(UniverseCandidate(symbol=symbol, base=symbol.split("/")[0], price=float(t.get("last") or 0),
                                                   quote_volume_24h=float(t.get("quote_volume_24h") or 0),
                                                   change_pct_24h=t.get("change_pct_24h"), ticker_spread_pct=t.get("ticker_spread_pct"),
                                                   bid=t.get("bid"), ask=t.get("ask")))
                else:
                    print(f"[WARN] explicit symbol not in tickers: {symbol}")
            reject_stats: dict[str, int] = {}
        else:
            pairs, reject_stats = build_universe(tickers, cfg, info, max_symbols=args.max_symbols)
        rejections.update(reject_stats)
        stats["universe_selected"] = len(pairs)
        print(f"[UNIVERSE] tickers={len(tickers)} selected={len(pairs)} rejected={sum(reject_stats.values())}")

        benchmarks, bench_errors = _fetch_benchmarks(client, cfg)
        if bench_errors:
            print(f"[WARN] benchmark fetch issues: {bench_errors}")
        regime_engine = RegimeEngine(benchmarks.get("btc", {}).get("4h"), benchmarks.get("eth", {}).get("4h"), cfg)
        asof_ms = client.now_ms
        regime, regime_detail = regime_engine.regime_at(asof_ms)
        print(f"[MARKET] regime={regime.value} score={regime_detail.get('composite_score', 'n/a')}")

        for pair in pairs:
            stats["symbols_attempted"] += 1
            try:
                result = _scan_one(client, pair.symbol, cfg, benchmarks, regime_engine, asof_ms, stats)
                if result is None:
                    continue
                decision, feat, _checks = result
                states[decision.stage.value] += 1
                _append_decision_log(cfg, {
                    "asof": _now_iso(), "symbol": decision.symbol, "stage": decision.stage.value,
                    "grade": decision.grade.value, "action": decision.action.value,
                    "score": decision.score.final, "regime": decision.regime.value,
                    "factors": decision.score.factors, "gate_failures": decision.hard_gate_failures,
                })
                if decision.action == Action.BUY:
                    buys.append((decision, feat))
                elif decision.action == Action.WATCHLIST:
                    watchlists.append((decision, feat))
                else:
                    rejections["decision:NO_TRADE"] += 1
                    for reason in (decision.hard_gate_failures or decision.weaknesses)[:1]:
                        rejections[reason[:80]] += 1
            except Exception as exc:
                errors += 1
                stats["symbol_errors"] += 1
                rejections[f"exception:{type(exc).__name__}"] += 1
                print(f"[ERROR] {pair.symbol}: {type(exc).__name__}: {str(exc)[:160]}")

        buys.sort(key=lambda x: x[0].score.final, reverse=True)
        watchlists.sort(key=lambda x: x[0].score.final, reverse=True)
        now_ts = client.now_ms / 1000.0
        cooldown_buy = cfg.num("state.buy_cooldown_hours")
        cooldown_watch = cfg.num("state.watch_cooldown_hours")

        # Skip duplicates before filling the per-run cap, so a symbol still in
        # cooldown does not waste a slot that a lower-ranked fresh setup can use.
        selected_buys: list[tuple[Any, dict[str, Any]]] = []
        max_buys = cfg.integer("runtime.max_signals_per_run")
        for decision, feat in buys:
            if len(selected_buys) >= max_buys:
                break
            if store.is_duplicate(decision.symbol, "BUY", decision.stage.value, now_ts,
                                  buy_cooldown_hours=cooldown_buy, watch_cooldown_hours=cooldown_watch):
                stats["deduplicated_buy"] += 1
                print(f"[DEDUP] BUY {decision.symbol} within {cooldown_buy:.0f}h cooldown")
                continue
            selected_buys.append((decision, feat))

        selected_watch: list[tuple[Any, dict[str, Any]]] = []
        if cfg.boolean("runtime.send_watchlist"):
            max_watch = cfg.integer("runtime.max_watchlist_per_run")
            for decision, feat in watchlists:
                if len(selected_watch) >= max_watch:
                    break
                if store.is_duplicate(decision.symbol, "WATCHLIST", decision.stage.value, now_ts,
                                      buy_cooldown_hours=cooldown_buy, watch_cooldown_hours=cooldown_watch):
                    stats["deduplicated_watchlist"] += 1
                    print(f"[DEDUP] WATCHLIST {decision.symbol} {decision.stage.value} within {cooldown_watch:.0f}h cooldown")
                    continue
                selected_watch.append((decision, feat))

        sent_count = 0
        buy_sent = watch_sent = 0

        for decision, feat in selected_buys:
            message = format_signal_message(decision, feat, cfg)
            signal_id = store.record_signal(decision, feat, sent=False, now_ts=now_ts,
                                            initial_status=None if dry_run else "PENDING")
            if dry_run:
                print("[DRY-RUN MESSAGE BEGIN]\n" + message + "\n[DRY-RUN MESSAGE END]")
                stats["dry_run_buy"] += 1
                continue
            if not token or not chat_id:
                store.mark_status(signal_id, "FAILED_NO_CREDENTIALS")
                stats["telegram_missing_credentials"] += 1
                print("[ERROR] Telegram credentials missing; no buy signal sent.")
                continue
            if send_telegram(message, token, chat_id):
                store.mark_sent(signal_id, now_ts=now_ts)
                sent_count += 1
                buy_sent += 1
                print(f"[SENT] BUY {decision.symbol} {decision.stage.value} grade={decision.grade.value} score={decision.score.final:.1f}")
            else:
                store.mark_status(signal_id, "FAILED_TELEGRAM")
                stats["telegram_failed"] += 1
                print(f"[ERROR] Telegram delivery failed for {decision.symbol}; not marked as sent")

        for decision, feat in selected_watch:
            message = format_signal_message(decision, feat, cfg)
            signal_id = store.record_signal(decision, feat, sent=False, now_ts=now_ts,
                                            initial_status=None if dry_run else "PENDING")
            if dry_run:
                print("[DRY-RUN WATCHLIST BEGIN]\n" + message + "\n[DRY-RUN WATCHLIST END]")
                stats["dry_run_watchlist"] += 1
                continue
            if not token or not chat_id:
                store.mark_status(signal_id, "FAILED_NO_CREDENTIALS")
                stats["telegram_missing_credentials"] += 1
                print("[ERROR] Telegram credentials missing; no watchlist signal sent.")
                continue
            if send_telegram(message, token, chat_id):
                store.mark_sent(signal_id, now_ts=now_ts)
                sent_count += 1
                watch_sent += 1
                print(f"[SENT] WATCHLIST {decision.symbol} {decision.stage.value} grade={decision.grade.value} score={decision.score.final:.1f}")
            else:
                store.mark_status(signal_id, "FAILED_TELEGRAM")
                stats["telegram_failed"] += 1
                print(f"[ERROR] Telegram delivery failed for {decision.symbol}; not marked as sent")

        if allow_send and not args.no_outcomes:
            try:
                outcome_stats = update_outcomes(client, store, cfg)
                print(f"[OUTCOMES] {outcome_stats}")
                stats.update({f"outcome_{k}": v for k, v in outcome_stats.items()})
            except Exception as exc:
                print(f"[WARN] outcome tracking failed: {type(exc).__name__}")
        else:
            print("[OUTCOMES] skipped (dry run or disabled)")

        delivery_failures = stats.get("telegram_failed", 0) + stats.get("telegram_missing_credentials", 0)
        summary = {
            "stats": dict(sorted(stats.items())),
            "stages": dict(sorted(states.items())),
            "top_rejections": rejections.most_common(15),
            "buys_candidates": len(buys), "buys_selected": len(selected_buys),
            "watchlists_candidates": len(watchlists), "watchlists_selected": len(selected_watch),
            "sent": sent_count, "errors": errors, "delivery_failures": delivery_failures,
        }
        store.finish_run(run_id, _now_iso(), stats["symbols_attempted"], len(selected_buys), len(selected_watch),
                         sent_count, errors, summary)
        print("\n[SUMMARY]")
        for key, value in sorted(stats.items()):
            print(f"  {key}: {value}")
        print(f"  buys_candidates: {len(buys)}")
        print(f"  buys_selected: {len(selected_buys)}")
        print(f"  watchlists_candidates: {len(watchlists)}")
        print(f"  watchlists_selected: {len(selected_watch)}")
        print(f"  sent: {sent_count}")
        print(f"  delivery_failures: {delivery_failures}")
        print("[STAGE COUNTS (setup candidates)]")
        for key, value in sorted(states.items()):
            print(f"  {key}: {value}")
        print("[TOP REJECTION REASONS]")
        for reason, count in rejections.most_common(15):
            print(f"  {count} x {reason}")
        print(f"[SCANNER] done sent={sent_count} buys_candidates={len(buys)} buys_selected={len(selected_buys)} "
              f"watchlist_candidates={len(watchlists)} watchlist_selected={len(selected_watch)} "
              f"errors={errors} delivery_failures={delivery_failures} dry_run={dry_run}")
        if dry_run:
            print("[SCANNER] DRY RUN ONLY: no Telegram message was sent. Enable runtime.allow_send=true and pass --send.")
        if errors > 0 or delivery_failures > 0:
            print(f"[SCANNER] completed with errors: symbol_errors={errors} delivery_failures={delivery_failures}")
            return 2
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
