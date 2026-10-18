"""
Main scanner pipeline.
"""

from __future__ import annotations

from typing import Any, Dict, List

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
    load_env()
    settings = load_settings()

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

    print("[SCANNER] Starting MEXC Spot scanner v2")

    try:
        tickers = client.fetch_tickers()
    except Exception:
        print("[SCANNER] Failed to fetch tickers")
        return

    pairs = []

    for ticker in tickers.values():
        try:
            evaluation = evaluate_ticker(ticker, universe_cfg)
            if evaluation.is_qualified:
                pairs.append(evaluation)
        except Exception:
            continue

    pairs.sort(key=lambda x: x.volume_24h_usd, reverse=True)

    top_n = int(universe_cfg.get("top_n_by_volume", 200))
    pairs = pairs[:top_n]

    print(f"[SCANNER] Qualified pairs after universe filter: {len(pairs)}")

    # BTC context
    try:
        btc_1h = add_indicators(
            client.fetch_closed_ohlcv(
                "BTC/USDT",
                "1h",
                int(exchange_cfg["candle_limit"].get("1h", 200)),
            )
        )
    except Exception:
        btc_1h = None

    try:
        btc_4h = add_indicators(
            client.fetch_closed_ohlcv(
                "BTC/USDT",
                "4h",
                int(exchange_cfg["candle_limit"].get("4h", 180)),
            )
        )
    except Exception:
        btc_4h = None

    regime = (
        classify_btc_regime(btc_4h)
        if btc_4h is not None and not btc_4h.empty
        else MarketRegime.UNKNOWN
    )

    print(f"[SCANNER] BTC regime: {regime.value}")

    sent_count = 0
    max_signals = int(universe_cfg.get("max_signals_per_run", 5))

    for pair in pairs:
        if sent_count >= max_signals:
            break

        symbol = pair.symbol

        try:
            df_1h = add_indicators(
                client.fetch_closed_ohlcv(
                    symbol,
                    "1h",
                    int(exchange_cfg["candle_limit"].get("1h", 200)),
                )
            )

            if df_1h.empty or len(df_1h) < int(strat_cfg.get("min_bars", 80)):
                continue

            df_4h = add_indicators(
                client.fetch_closed_ohlcv(
                    symbol,
                    "4h",
                    int(exchange_cfg["candle_limit"].get("4h", 180)),
                )
            )

            if df_4h.empty or len(df_4h) < 50:
                continue

            feat = build_feature_snapshot(df_1h, df_4h, btc_1h, settings)

            if not feat.get("valid", False):
                continue

            state_name, _ = classify_symbol(feat, regime, settings)

            # Do not fetch order book for hopeless states.
            if state_name in (
                SymbolState.DOWNTREND,
                SymbolState.SIDEWAYS,
                SymbolState.INSUFFICIENT_DATA,
            ):
                continue

            liquidity = None

            if state_name in (
                SymbolState.ACCUMULATION,
                SymbolState.EARLY_REVERSAL,
                SymbolState.BREAKOUT,
            ):
                try:
                    liquidity = client.fetch_order_book_metrics(
                        symbol,
                        limit=int(exchange_cfg.get("orderbook_depth_limit", 50)),
                        notional_usd=float(exchange_cfg.get("orderbook_notional_usd", 1000.0)),
                    )
                except Exception:
                    liquidity = None

            decision = evaluate_signal(
                symbol=symbol,
                state_name=state_name,
                feat=feat,
                liquidity=liquidity,
                regime=regime,
                settings=settings,
            )

            if decision.action not in ("CONFIRMED_BREAKOUT", "EARLY_SETUP"):
                continue

            if decision.action == "EARLY_SETUP" and not bool(strat_cfg.get("allow_early_setup", False)):
                continue

            trigger_level = float(feat.get("resistance", 0.0))
            key = dedup_key(symbol, decision.action, trigger_level)

            if not is_due(state, key, window_seconds):
                continue

            message = format_signal_message(decision, feat, liquidity, pair)

            if bot_token and chat_id:
                ok = send_telegram(message, bot_token, chat_id)
                if ok:
                    mark_sent(state, key)
                    sent_count += 1
                    print(f"[SCANNER] Sent {decision.action} for {symbol}")
                else:
                    print(f"[SCANNER] Telegram send failed for {symbol}")
            else:
                print(f"[SCANNER] No Telegram credentials. Would send: {symbol} {decision.action}")

        except Exception:
            continue

    save_state(state_file, state)
    print(f"[SCANNER] Done. Signals sent: {sent_count}")


if __name__ == "__main__":
    main()
