"""One-pass MEXC Spot scanner with auditable rejection diagnostics."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from src.classifier import SymbolState, classify_symbol
from src.config import get_secret, load_env, load_settings
from src.exchange import ExchangeClient
from src.features import add_indicators, build_feature_snapshot
from src.regime import MarketRegime, classify_btc_regime
from src.scoring import evaluate_signal
from src.state import dedup_key, is_due, load_state, mark_sent, save_state
from src.telegram import format_signal_message, send_telegram
from src.universe import evaluate_ticker


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only MEXC Spot signal scanner")
    parser.add_argument("--send", action="store_true", help="Allow Telegram delivery even if runtime.dry_run is true")
    parser.add_argument("--max-symbols", type=int, default=0, help="Limit scanned symbols (0 = universe top_n_by_volume)")
    args = parser.parse_args()
    load_env()
    settings = load_settings()
    bot_token, chat_id = get_secret("TELEGRAM_BOT_TOKEN"), get_secret("TELEGRAM_CHAT_ID")
    runtime = settings.get("runtime", {})
    dry_run = bool(runtime.get("dry_run", True)) and not args.send
    exchange_cfg, universe_cfg = settings["exchange"], settings["universe"]
    strat_cfg, dedup_cfg = settings["strategy"], settings["dedup"]
    state_file = str(dedup_cfg.get("state_file", "data/sent_signals.json"))
    window_seconds = int(float(dedup_cfg.get("window_hours", 4)) * 3600)
    state = load_state(state_file, window_seconds)
    client = ExchangeClient(settings)
    stats: Counter[str] = Counter()
    state_counts: Counter[str] = Counter()
    reject_reasons: Counter[str] = Counter()
    print(f"[SCANNER] Start UTC={datetime.now(timezone.utc).isoformat()} dry_run={dry_run}")
    print("[SCANNER] Public MEXC Spot data only; no order execution endpoints.")

    try:
        tickers = client.fetch_tickers()
    except Exception as exc:
        print(f"[FATAL] Cannot fetch MEXC tickers: {type(exc).__name__}: {exc}")
        return
    stats["tickers_received"] = len(tickers)
    pairs = []
    for ticker in tickers.values():
        try:
            evaluation = evaluate_ticker(ticker, universe_cfg)
            if evaluation.is_qualified:
                pairs.append(evaluation)
                stats["universe_qualified"] += 1
            else:
                stats["universe_rejected"] += 1
                reject_reasons[evaluation.reason or "unknown universe rejection"] += 1
        except Exception as exc:
            stats["ticker_evaluation_errors"] += 1
            reject_reasons[f"ticker error: {type(exc).__name__}"] += 1
    pairs.sort(key=lambda p: p.volume_24h_usd, reverse=True)
    limit = int(universe_cfg.get("top_n_by_volume", 120))
    if args.max_symbols > 0:
        limit = min(limit, args.max_symbols)
    pairs = pairs[:limit]
    stats["symbols_scanned"] = len(pairs)
    print(f"[UNIVERSE] tickers={stats['tickers_received']} qualified={stats['universe_qualified']} selected={len(pairs)} rejected={stats['universe_rejected']}")

    try:
        btc_1h = add_indicators(client.fetch_closed_ohlcv("BTC/USDT", "1h", int(exchange_cfg["candle_limit"].get("1h", 220))))
        btc_4h = add_indicators(client.fetch_closed_ohlcv("BTC/USDT", "4h", int(exchange_cfg["candle_limit"].get("4h", 180))))
        if btc_1h.empty or btc_4h.empty:
            raise RuntimeError("BTC candles are empty after closed-candle validation")
        regime = classify_btc_regime(btc_4h)
        print(f"[MARKET] BTC regime={regime.value} BTC_1H={len(btc_1h)} BTC_4H={len(btc_4h)}")
    except Exception as exc:
        btc_1h = btc_4h = None
        regime = MarketRegime.UNKNOWN
        print(f"[WARN] BTC context unavailable ({type(exc).__name__}); RS will be neutral and regime UNKNOWN")

    sent_count = 0
    candidates = []
    max_signals = int(universe_cfg.get("max_signals_per_run", 5))
    for pair in pairs:
        symbol = pair.symbol
        stats["symbol_attempts"] += 1
        try:
            df_1h_raw = client.fetch_closed_ohlcv(symbol, "1h", int(exchange_cfg["candle_limit"].get("1h", 220)))
            df_4h_raw = client.fetch_closed_ohlcv(symbol, "4h", int(exchange_cfg["candle_limit"].get("4h", 180)))
            df_1h, df_4h = add_indicators(df_1h_raw), add_indicators(df_4h_raw)
            if df_1h.empty or df_4h.empty or len(df_1h) < int(strat_cfg.get("min_bars", 80)) or len(df_4h) < 50:
                stats["insufficient_candles"] += 1
                reject_reasons["insufficient closed candles"] += 1
                continue
            feat = build_feature_snapshot(df_1h, df_4h, btc_1h, settings)
            if not feat.get("valid", False):
                stats["invalid_features"] += 1
                reject_reasons["invalid feature snapshot"] += 1
                continue
            feat["ticker_spread_pct"] = float(pair.spread_pct)
            stats["features_built"] += 1
            state_name, classification_reasons = classify_symbol(feat, regime, settings)
            state_counts[state_name.value] += 1
            stats["classified"] += 1
            if state_name in (SymbolState.DOWNTREND, SymbolState.SIDEWAYS, SymbolState.INSUFFICIENT_DATA, SymbolState.LATE_EXTENSION, SymbolState.PUMP_RISK):
                stats["state_rejected"] += 1
                reject_reasons[f"state:{state_name.value}"] += 1
                continue

            liquidity = None
            try:
                liquidity = client.fetch_order_book_metrics(symbol)
                stats["orderbook_success"] += 1
            except Exception as exc:
                stats["orderbook_unavailable"] += 1
                # Ticker spread is still a hard observable liquidity guard. Unknown depth
                # is reported and scored conservatively instead of silently killing all setups.
                print(f"[WARN] {symbol}: order book unavailable ({type(exc).__name__}); using conservative unknown-depth score")
            decision = evaluate_signal(symbol, state_name, feat, liquidity, regime, settings)
            stats[f"decision:{decision.action}"] += 1
            if decision.action not in ("CONFIRMED_BREAKOUT", "EARLY_SETUP"):
                reject_reasons[(decision.reasons[0] if decision.reasons else "decision gate not met")] += 1
                continue
            # One candidate per symbol/action/closed 1h candle, rather than a changing price key.
            candle_id = str(df_1h["timestamp"].iloc[-1])
            key = dedup_key(symbol, decision.action, candle_id)
            if not is_due(state, key, window_seconds):
                stats["deduplicated"] += 1
                continue
            candidates.append((decision, feat, liquidity, pair, key, classification_reasons))
            print(f"[CANDIDATE] {symbol} {decision.action} score={decision.score.final if decision.score else 0:.1f} state={state_name.value} reasons={' | '.join(decision.reasons[:2])}")
        except Exception as exc:
            stats["symbol_errors"] += 1
            reject_reasons[f"symbol exception:{type(exc).__name__}"] += 1
            print(f"[ERROR] {symbol}: {type(exc).__name__}: {exc}")

    # Prefer higher score, then breakout confirmation over early candidates.
    candidates.sort(key=lambda x: (x[0].score.final if x[0].score else 0, x[0].action == "CONFIRMED_BREAKOUT"), reverse=True)
    for decision, feat, liquidity, pair, key, _classification_reasons in candidates[:max_signals]:
        message = format_signal_message(decision, feat, liquidity, pair)
        if dry_run:
            print("[DRY-RUN MESSAGE BEGIN]\n" + message + "\n[DRY-RUN MESSAGE END]")
            stats["dry_run_candidates"] += 1
            continue
        if not bot_token or not chat_id:
            print("[ERROR] Telegram credentials missing; no signal sent. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.")
            stats["telegram_missing_credentials"] += 1
            continue
        if send_telegram(message, bot_token, chat_id):
            mark_sent(state, key)
            sent_count += 1
            stats["telegram_sent"] += 1
            print(f"[SENT] {decision.action} {decision.symbol}")
        else:
            stats["telegram_failed"] += 1
            print(f"[ERROR] Telegram delivery failed for {decision.symbol}; signal not marked as sent")

    save_state(state_file, state)
    print("\n[SUMMARY]")
    for key, value in sorted(stats.items()): print(f"  {key}: {value}")
    print("[STATE COUNTS]")
    for key, value in sorted(state_counts.items()): print(f"  {key}: {value}")
    print("[TOP REJECTION REASONS]")
    for reason, count in reject_reasons.most_common(15): print(f"  {count} x {reason}")
    print(f"[SCANNER] Done. Telegram sent={sent_count}; dry-run candidates={stats['dry_run_candidates']}; total candidate decisions={len(candidates)}")
    if dry_run:
        print("[SCANNER] DRY RUN ONLY: no Telegram message was sent. Set runtime.dry_run=false or use --send after reviewing output.")

if __name__ == "__main__":
    main()
