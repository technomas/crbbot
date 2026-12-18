"""تشغيل مسح MEXC مع قفل إرسال بمفتاحين وسجل قرارات قابل للتدقيق."""
from __future__ import annotations

import pandas as pd
import argparse
import json
import logging
import os
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict

from src import STRATEGY_VERSION, __version__
from src.classifier import SymbolState, classify_symbol
from src.config import get_secret, load_env, load_settings
from src.exchange import ExchangeClient
from src.features import add_indicators, build_feature_snapshot
from src.regime import MarketRegime, classify_btc_regime
from src.scoring import evaluate_signal
from src.state import dedup_key, is_due, load_state, mark_sent, save_state
from src.telegram import format_signal_message, send_telegram
from src.universe import evaluate_ticker

log = logging.getLogger("scanner")

REJECTED_STATES = (
    SymbolState.DOWNTREND, SymbolState.SIDEWAYS, SymbolState.INSUFFICIENT_DATA,
    SymbolState.LATE_EXTENSION, SymbolState.PUMP_RISK,
)


def resolve_send_mode(args_send: bool, runtime: Dict[str, Any]) -> bool:
    """الإرسال يتطلب مفتاحين مستقلين: علم --send و allow_send=true.

    مفتاح dry_run القديم، إن وُجد بقيمة true، يعمل كمفتاح إيقاف إضافي.
    """
    if not args_send:
        return False
    if runtime.get("dry_run") is True:
        return False
    return bool(runtime.get("allow_send", False))


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except (ValueError, TypeError):
            return str(obj)
    if isinstance(obj, float) and obj != obj:
        return None
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def append_journal(path: str, record: Dict[str, Any]) -> None:
    """سجل إضافة فقط. هذا هو المصدر الذي سنبني منه التحقق الإحصائي لاحقًا."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(_jsonable(record), ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only MEXC Spot signal scanner")
    parser.add_argument("--send", action="store_true",
                        help="مفتاح الإرسال الأول. يتطلب أيضًا runtime.allow_send=true")
    parser.add_argument("--max-symbols", type=int, default=0,
                        help="حدّ عدد الرموز المفحوصة (0 = كل الكون). مفيد لأول تشغيل")
    args = parser.parse_args()

    load_env()
    settings = load_settings()
    runtime = settings.get("runtime", {})

    logging.basicConfig(
        level=getattr(logging, str(runtime.get("log_level", "INFO")).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
    )

    send_mode = resolve_send_mode(args.send, runtime)
    run_id = uuid.uuid4().hex[:12]
    journal_path = str(runtime.get("journal_path", "data/decisions.jsonl"))
    symbol_delay = max(0.0, float(runtime.get("symbol_delay_ms", 120)) / 1000.0)

    bot_token = get_secret("TELEGRAM_BOT_TOKEN")
    chat_id = get_secret("TELEGRAM_CHAT_ID")

    exchange_cfg = settings["exchange"]
    universe_cfg = settings["universe"]
    strat_cfg = settings["strategy"]
    dedup_cfg = settings["dedup"]

    state_file = str(dedup_cfg.get("state_file", "data/sent_signals.json"))
    window_seconds = int(float(dedup_cfg.get("window_hours", 4)) * 3600)
    state = load_state(state_file, window_seconds)
    client = ExchangeClient(settings)

    stats: Counter[str] = Counter()
    state_counts: Counter[str] = Counter()
    reject_reasons: Counter[str] = Counter()

    log.info("run_id=%s engine=%s strategy=%s send_mode=%s",
             run_id, __version__, STRATEGY_VERSION, send_mode)
    if not send_mode:
        log.info("وضع تجريبي: لن تُرسل أي رسالة. الإرسال يحتاج --send و allow_send=true")

    try:
        tickers = client.fetch_tickers()
    except Exception as exc:
        log.error("تعذّر جلب التيكرات: %s", type(exc).__name__)
        return

    stats["tickers_received"] = len(tickers)
    pairs = []
    for ticker in tickers.values():
        try:
            evaluation = evaluate_ticker(ticker, universe_cfg)
        except Exception as exc:
            stats["ticker_evaluation_errors"] += 1
            reject_reasons[f"ticker error: {type(exc).__name__}"] += 1
            continue
        if evaluation.is_qualified:
            pairs.append(evaluation)
            stats["universe_qualified"] += 1
        else:
            stats["universe_rejected"] += 1
            reject_reasons[evaluation.reason or "unknown universe rejection"] += 1

    pairs.sort(key=lambda p: p.volume_24h_usd, reverse=True)
    pairs = pairs[: int(universe_cfg.get("top_n_by_volume", 120))]
    if args.max_symbols > 0:
        pairs = pairs[: args.max_symbols]
    stats["symbols_scanned"] = len(pairs)
    log.info("universe: received=%d qualified=%d selected=%d",
             stats["tickers_received"], stats["universe_qualified"], len(pairs))

    try:
        btc_1h = add_indicators(client.fetch_closed_ohlcv(
            "BTC/USDT", "1h", int(exchange_cfg["candle_limit"].get("1h", 220))))
        btc_4h = add_indicators(client.fetch_closed_ohlcv(
            "BTC/USDT", "4h", int(exchange_cfg["candle_limit"].get("4h", 180))))
        if btc_1h.empty or btc_4h.empty:
            raise RuntimeError("BTC candles empty after validation")
        regime = classify_btc_regime(btc_4h)
        log.info("BTC regime=%s bars_1h=%d bars_4h=%d", regime.value, len(btc_1h), len(btc_4h))
    except Exception as exc:
        log.error("سياق BTC غير متاح (%s)", type(exc).__name__)
        if strat_cfg.get("require_btc_context", True):
            log.error("require_btc_context=true ولا يمكن إنتاج أي إشارة - إيقاف التشغيل بدل استهلاك ~360 طلبًا")
            save_state(state_file, state)
            return
        btc_1h = None
        regime = MarketRegime.UNKNOWN

    candidates = []
    max_signals = int(universe_cfg.get("max_signals_per_run", 5))

    for pair in pairs:
        symbol = pair.symbol
        stats["symbol_attempts"] += 1
        record: Dict[str, Any] = {
            "run_id": run_id,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
            "engine_version": __version__,
            "strategy_version": STRATEGY_VERSION,
            "symbol": symbol,
            "btc_regime": regime.value,
            "volume_24h_usd": pair.volume_24h_usd,
            "ticker_spread_pct": pair.spread_pct,
        }
        try:
            df_1h = add_indicators(client.fetch_closed_ohlcv(
                symbol, "1h", int(exchange_cfg["candle_limit"].get("1h", 220))))
            df_4h = add_indicators(client.fetch_closed_ohlcv(
                symbol, "4h", int(exchange_cfg["candle_limit"].get("4h", 180))))

            if df_1h.empty or df_4h.empty or len(df_1h) < int(strat_cfg.get("min_bars", 80)) or len(df_4h) < 50:
                stats["insufficient_candles"] += 1
                reject_reasons["insufficient closed candles"] += 1
                record["outcome"] = "insufficient_candles"
                continue

            feat = build_feature_snapshot(df_1h, df_4h, btc_1h, settings)
            if not feat.get("valid", False):
                stats["invalid_features"] += 1
                reject_reasons["invalid feature snapshot"] += 1
                record["outcome"] = "invalid_features"
                continue

            last_ts = df_1h["timestamp"].iloc[-1]
            feat["signal_candle_close_utc"] = (last_ts + __import__("pandas").Timedelta(hours=1)).isoformat()
            feat["ticker_spread_pct"] = float(pair.spread_pct)
            feat["volume_24h_usd"] = float(pair.volume_24h_usd)
            stats["features_built"] += 1

            state_name, class_reasons = classify_symbol(feat, regime, settings)
            state_counts[state_name.value] += 1
            record["state"] = state_name.value
            record["classification_reasons"] = class_reasons
            record["features"] = feat

            if state_name in REJECTED_STATES:
                stats["state_rejected"] += 1
                reject_reasons[f"state:{state_name.value}"] += 1
                record["outcome"] = f"state_rejected:{state_name.value}"
                continue

            liquidity = None
            try:
                liquidity = client.fetch_order_book_metrics(symbol)
                stats["orderbook_success"] += 1
            except Exception as exc:
                stats["orderbook_unavailable"] += 1
                log.warning("%s: دفتر الأوامر غير متاح (%s)", symbol, type(exc).__name__)
            record["liquidity"] = liquidity

            decision = evaluate_signal(symbol, state_name, feat, liquidity, regime, settings)
            record["action"] = decision.action
            record["score"] = decision.score.__dict__ if decision.score else None
            record["decision_reasons"] = decision.reasons
            record["entry_price"] = decision.entry_price
            record["invalidation_price"] = decision.invalidation_price
            record["targets"] = decision.targets
            stats[f"decision:{decision.action}"] += 1

            if decision.action not in ("CONFIRMED_BREAKOUT", "EARLY_SETUP"):
                for reason in decision.reasons or ["decision gate not met"]:
                    reject_reasons[reason] += 1
                record["outcome"] = "decision_rejected"
                continue

            key = dedup_key(symbol, decision.action)
            if not is_due(state, key, window_seconds):
                stats["deduplicated"] += 1
                record["outcome"] = "deduplicated"
                continue

            candidates.append((decision, feat, liquidity, pair, key))
            record["outcome"] = "candidate"
            log.info("candidate %s %s score=%.1f", symbol, decision.action,
                     decision.score.final if decision.score else 0.0)

        except Exception as exc:
            stats["symbol_errors"] += 1
            reject_reasons[f"symbol exception:{type(exc).__name__}"] += 1
            record["outcome"] = f"exception:{type(exc).__name__}"
            log.error("%s: %s", symbol, type(exc).__name__)
        finally:
            try:
                append_journal(journal_path, record)
            except OSError as exc:
                log.warning("تعذّر كتابة السجل: %s", type(exc).__name__)
            if symbol_delay:
                time.sleep(symbol_delay)

    candidates.sort(key=lambda x: (x[0].score.final if x[0].score else 0.0,
                                   x[0].action == "CONFIRMED_BREAKOUT"), reverse=True)

    sent_count = 0
    for decision, feat, liquidity, pair, key in candidates[:max_signals]:
        message = format_signal_message(decision, feat, liquidity, pair)
        if not send_mode:
            log.info("[DRY-RUN]\n%s", message)
            stats["dry_run_candidates"] += 1
            continue
        if not bot_token or not chat_id:
            log.error("بيانات اعتماد Telegram مفقودة - لم تُرسل إشارة")
            stats["telegram_missing_credentials"] += 1
            continue
        if send_telegram(message, bot_token, chat_id):
            mark_sent(state, key)
            save_state(state_file, state)  # حفظ فوري: يمنع التكرار عند الانهيار (B42)
            sent_count += 1
            stats["telegram_sent"] += 1
            log.info("sent %s %s", decision.action, decision.symbol)
        else:
            stats["telegram_failed"] += 1
            log.error("فشل تسليم %s - لم تُعلَّم كمُرسَلة", decision.symbol)

    save_state(state_file, state)
    log.info("summary: %s", dict(sorted(stats.items())))
    log.info("state counts: %s", dict(sorted(state_counts.items())))
    log.info("top rejections: %s", reject_reasons.most_common(15))
    log.info("done run_id=%s sent=%d dry_run=%d candidates=%d journal=%s",
             run_id, sent_count, stats["dry_run_candidates"], len(candidates), journal_path)


if __name__ == "__main__":
    main()
