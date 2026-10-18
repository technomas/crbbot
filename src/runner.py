"""One-pass MEXC Spot scanner with auditable rejection diagnostics."""
from __future__ import annotations
import argparse
import pandas as pd
from collections import Counter
from datetime import datetime, timedelta, timezone

from src.classifier import SymbolState, classify_symbol
from src.config import get_secret, load_env, load_settings
from src.exchange import ExchangeClient
from src.features import add_indicators, build_feature_snapshot
from src.regime import MarketRegime, classify_btc_regime
from src.scoring import evaluate_signal
from src.state import dedup_key, is_due, load_state, mark_sent, save_state
from src.telegram import format_signal_message, send_telegram
from src.universe import evaluate_ticker


def _closed_candle_age_hours(frame: pd.DataFrame, timeframe_hours: int, now_utc: datetime) -> float:
    """Age of the latest fully closed candle; negative means its close is in the future."""
    if frame is None or frame.empty or "timestamp" not in frame.columns:
        return float("inf")
    stamp = pd.Timestamp(frame["timestamp"].iloc[-1])
    if pd.isna(stamp):
        return float("inf")
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    close_time = stamp + pd.Timedelta(hours=timeframe_hours)
    return (pd.Timestamp(now_utc) - close_time).total_seconds() / 3600.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only MEXC Spot signal scanner")
    parser.add_argument("--send", action="store_true", help="Allow Telegram delivery even if runtime.dry_run is true")
    args = parser.parse_args()
    load_env()
    settings = load_settings()
    bot_token, chat_id = get_secret("TELEGRAM_BOT_TOKEN"), get_secret("TELEGRAM_CHAT_ID")
    runtime = settings.get("runtime", {})
    dry_run = bool(runtime.get("dry_run", True)) and not args.send
    exchange_cfg, universe_cfg = settings["exchange"], settings["universe"]
    strat_cfg, dedup_cfg = settings["strategy"], settings["dedup"]
    signal_tf = str(exchange_cfg.get("signal_timeframe", "1h"))
    context_tf = str(exchange_cfg.get("structure_timeframe", "4h"))
    # Feature horizons (72 elapsed hours for relative strength, 20/50-candle EMAs, 168 closed 1h candles) are calibrated for 1h/4h.
    if signal_tf != "1h" or context_tf != "4h":
        print(f"[FATAL] Strategy currently requires signal_timeframe=1h and structure_timeframe=4h; got {signal_tf}/{context_tf}")
        return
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
    pairs = pairs[:int(universe_cfg.get("top_n_by_volume", 120))]
    stats["symbols_scanned"] = len(pairs)
    print(f"[UNIVERSE] tickers={stats['tickers_received']} qualified={stats['universe_qualified']} selected={len(pairs)} rejected={stats['universe_rejected']}")

    try:
        btc_1h = add_indicators(client.fetch_closed_ohlcv("BTC/USDT", signal_tf, int(exchange_cfg["candle_limit"].get(signal_tf, 220))))
        btc_4h = add_indicators(client.fetch_closed_ohlcv("BTC/USDT", context_tf, int(exchange_cfg["candle_limit"].get(context_tf, 180))))
        if btc_1h.empty or btc_4h.empty:
            raise RuntimeError("BTC candles are empty after closed-candle validation")
        btc_now = datetime.now(timezone.utc)
        btc_1h_age_minutes = _closed_candle_age_hours(btc_1h, 1, btc_now) * 60.0
        btc_4h_age_hours = _closed_candle_age_hours(btc_4h, 4, btc_now)
        max_btc_1h_age = float(exchange_cfg.get("max_signal_candle_age_minutes", 120))
        max_btc_4h_age = float(exchange_cfg.get("max_context_candle_age_hours", 6))
        if btc_1h_age_minutes < -1 or btc_4h_age_hours < -1:
            raise RuntimeError("BTC candle close timestamp is in the future")
        if btc_1h_age_minutes > max_btc_1h_age:
            raise RuntimeError(f"BTC 1h candles are stale ({btc_1h_age_minutes:.0f}m > {max_btc_1h_age:.0f}m)")
        if btc_4h_age_hours > max_btc_4h_age:
            raise RuntimeError(f"BTC 4h context is stale ({btc_4h_age_hours:.1f}h > {max_btc_4h_age:.1f}h)")
        regime = classify_btc_regime(btc_4h)
        print(f"[MARKET] BTC regime={regime.value} BTC_1H={len(btc_1h)} BTC_4H={len(btc_4h)} BTC_1H_AGE={btc_1h_age_minutes:.1f}m BTC_4H_AGE={btc_4h_age_hours:.2f}h")
    except Exception as exc:
        btc_1h = btc_4h = None
        regime = MarketRegime.UNKNOWN
        print(f"[WARN] BTC context unavailable ({type(exc).__name__})")

    # The strategy explicitly uses BTC as market regime and relative-strength
    # reference. Continuing without it would silently downgrade a key condition.
    if bool(strat_cfg.get("require_btc_context", True)) and (
        btc_1h is None or btc_4h is None or regime == MarketRegime.UNKNOWN
    ):
        print("[FATAL] BTC 1h/4h context is unavailable or unclassifiable; refusing to evaluate signals with incomplete market context.")
        print(f"[SUMMARY] tickers_received={stats['tickers_received']} universe_qualified={stats['universe_qualified']} symbols_scanned={stats['symbols_scanned']} symbol_attempts=0 signals_evaluated=0")
        return

    sent_count = 0
    candidates = []
    max_signals = int(universe_cfg.get("max_signals_per_run", 5))
    for pair in pairs:
        symbol = pair.symbol
        stats["symbol_attempts"] += 1
        try:
            df_1h_raw = client.fetch_closed_ohlcv(symbol, signal_tf, int(exchange_cfg["candle_limit"].get(signal_tf, 220)))
            df_4h_raw = client.fetch_closed_ohlcv(symbol, context_tf, int(exchange_cfg["candle_limit"].get(context_tf, 180)))
            df_1h, df_4h = add_indicators(df_1h_raw), add_indicators(df_4h_raw)
            if df_1h.empty or df_4h.empty or len(df_1h) < int(strat_cfg.get("min_bars", 80)) or len(df_4h) < 50:
                stats["insufficient_candles"] += 1
                reject_reasons["insufficient closed candles"] += 1
                continue

            now_utc = datetime.now(timezone.utc)
            one_h_closed_at = pd.Timestamp(df_1h["timestamp"].iloc[-1]).to_pydatetime() + timedelta(hours=1)
            four_h_closed_at = pd.Timestamp(df_4h["timestamp"].iloc[-1]).to_pydatetime() + timedelta(hours=4)
            age_1h_minutes = (now_utc - one_h_closed_at).total_seconds() / 60.0
            age_4h_hours = (now_utc - four_h_closed_at).total_seconds() / 3600.0
            max_1h_age = float(exchange_cfg.get("max_signal_candle_age_minutes", 120))
            max_4h_age = float(exchange_cfg.get("max_context_candle_age_hours", 6))
            if age_1h_minutes < -1 or age_4h_hours < -1:
                stats["future_timestamp_rows"] += 1
                reject_reasons["candle close timestamp is in the future"] += 1
                continue
            if age_1h_minutes > max_1h_age:
                stats["stale_signal_candles"] += 1
                reject_reasons[f"stale 1h candle ({age_1h_minutes:.0f}m > {max_1h_age:.0f}m)"] += 1
                continue
            if age_4h_hours > max_4h_age:
                stats["stale_context_candles"] += 1
                reject_reasons[f"stale 4h context ({age_4h_hours:.1f}h > {max_4h_age:.1f}h)"] += 1
                continue
            if btc_4h is not None:
                symbol_context_time = pd.Timestamp(df_4h["timestamp"].iloc[-1])
                btc_context_time = pd.Timestamp(btc_4h["timestamp"].iloc[-1])
                context_offset_hours = abs((symbol_context_time - btc_context_time).total_seconds()) / 3600.0
                max_context_offset = float(exchange_cfg.get("max_context_timestamp_offset_hours", 4.0))
                if context_offset_hours > max_context_offset:
                    stats["misaligned_context_candles"] += 1
                    reject_reasons[f"4h context not aligned with BTC ({context_offset_hours:.1f}h > {max_context_offset:.1f}h)"] += 1
                    continue

            feat = build_feature_snapshot(df_1h, df_4h, btc_1h, settings)
            if not feat.get("valid", False):
                stats["invalid_features"] += 1
                reject_reasons["invalid feature snapshot"] += 1
                continue
            feat["ticker_spread_pct"] = float(pair.spread_pct)
            feat["ticker_last_price"] = float(pair.last_price)
            stats["features_built"] += 1
            state_name, classification_reasons = classify_symbol(feat, regime, settings)
            state_counts[state_name.value] += 1
            stats["classified"] += 1
            if state_name in (SymbolState.DOWNTREND, SymbolState.SIDEWAYS, SymbolState.INSUFFICIENT_DATA, SymbolState.LATE_EXTENSION, SymbolState.PUMP_RISK):
                stats["state_rejected"] += 1
                reject_reasons[f"state:{state_name.value}"] += 1
                for classification_reason in classification_reasons:
                    reject_reasons[f"classification: {classification_reason}"] += 1
                continue

            liquidity = None
            try:
                liquidity = client.fetch_order_book_metrics(symbol)
                stats["orderbook_success"] += 1
            except Exception as exc:
                stats["orderbook_unavailable"] += 1
                # The default policy is fail-closed: without depth and slippage we do not
                # promote this symbol to a signal, unless require_orderbook_for_signal is disabled.
                if bool(strat_cfg.get("require_orderbook_for_signal", True)):
                    print(f"[WARN] {symbol}: order book unavailable ({type(exc).__name__}); signal eligibility will be blocked because depth/slippage are unverified")
                else:
                    print(f"[WARN] {symbol}: order book unavailable ({type(exc).__name__}); proceeding only with configured conservative unknown-liquidity scoring")
            decision = evaluate_signal(symbol, state_name, feat, liquidity, regime, settings)
            stats[f"decision:{decision.action}"] += 1
            if decision.action not in ("CONFIRMED_BREAKOUT", "EARLY_SETUP"):
                reject_reasons[(decision.reasons[0] if decision.reasons else "decision gate not met")] += 1
                continue
            # One candidate per symbol/action/closed 1h candle, rather than a changing price key.
            # A new candle must not bypass the configured per-symbol/action cooldown.
            key = dedup_key(symbol, decision.action)
            if not is_due(state, key, window_seconds):
                stats["deduplicated"] += 1
                continue
            candidates.append((decision, feat, liquidity, pair, key, classification_reasons))
            evidence = list(dict.fromkeys(classification_reasons + decision.reasons))
            print(f"[CANDIDATE] {symbol} {decision.action} score={decision.score.final if decision.score else 0:.2f}/100 state={state_name.value} reasons={' | '.join(evidence[:3])}")
        except Exception as exc:
            stats["symbol_errors"] += 1
            reject_reasons[f"symbol exception:{type(exc).__name__}"] += 1
            print(f"[ERROR] {symbol}: {type(exc).__name__}: {exc}")

    # Prefer higher score, then breakout confirmation over early candidates.
    candidates.sort(key=lambda x: (x[0].score.final if x[0].score else 0, x[0].action == "CONFIRMED_BREAKOUT"), reverse=True)
    stats["candidate_decisions"] = len(candidates)
    stats["candidates_ranked_out_by_limit"] = max(0, len(candidates) - max_signals)
    for decision, feat, liquidity, pair, key, classification_reasons in candidates[:max_signals]:
        # Include the actual classification evidence in the alert, not only the scoring gate.
        decision.reasons = list(dict.fromkeys(classification_reasons + decision.reasons))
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
    print(f"[SCANNER] Done. Telegram sent={sent_count}; dry-run candidates={stats['dry_run_candidates']}; candidate decisions={len(candidates)}; ranked out by run limit={max(0, len(candidates) - max_signals)}")
    if dry_run:
        print("[SCANNER] DRY RUN ONLY: no Telegram message was sent. Set runtime.dry_run=false or use --send after reviewing output.")

if __name__ == "__main__":
    main()
