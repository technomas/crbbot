"""
Main Execution Scanner Pipeline with Interactive Funnel Telemetry.
Scans MEXC Spot, logs qualification counts at each stage, and broadcasts signals.
"""

import json
import os
import time

from src.data.universe import UniverseManager, UniverseFilterConfig
from src.data.mexc_client import MexcSpotClient
from src.strategy.pivot_engine import PivotEngine
from src.strategy.bottom_detector import BottomDetector
from src.strategy.confluence_engine import ConfluenceEngine, ConfluenceStatus
from src.strategy.trade_mechanics import TradeMechanicsEngine
from src.telegram.broadcaster import format_crypto_hand_signal, send_telegram_alert

STATE_FILE = "data/sent_signals.json"
DEDUPLICATION_WINDOW_SECONDS = 4 * 3600


def load_sent_signals():
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        now = time.time()
        return {k: v for k, v in data.items() if (now - v) < DEDUPLICATION_WINDOW_SECONDS}
    except Exception:
        return {}


def save_sent_signals(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def main():
    print("\n=======================================================")
    print("🚀 [SCANNER] Starting MEXC Spot Quantitative Scan...")
    print("=======================================================")

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    min_volume = float(os.getenv("MIN_24H_VOLUME", "200000.0"))

    universe_mgr = UniverseManager(UniverseFilterConfig(min_24h_volume_usd=min_volume, max_spread_pct=0.60))
    client = MexcSpotClient()
    pivot_engine = PivotEngine(max_allowed_distance_pct=14.0)
    bottom_detector = BottomDetector(min_drop_pct=8.0, max_drift_from_base_pct=9.0)
    confluence_engine = ConfluenceEngine()
    trade_engine = TradeMechanicsEngine()

    sent_signals = load_sent_signals()

    try:
        tickers = client.exchange.fetch_tickers()
    except Exception as exc:
        print(f"❌ [Error] Failed to fetch tickers from MEXC: {exc}")
        return

    print(f"📊 [STAGE 1] Total tickers retrieved from MEXC: {len(tickers)}")

    qualified_pairs = []
    for symbol, ticker in tickers.items():
        pair = universe_mgr.evaluate_ticker(ticker)
        if pair.is_qualified:
            qualified_pairs.append((pair, ticker))

    print(f"💎 [STAGE 2] Volume & Spread Qualified Pairs: {len(qualified_pairs)}")

    # فحص أفضل 100 زوج مؤهل لتغطية عملات الـ 500k-850k
    target_pairs = qualified_pairs[:100]
    print(f"🔍 [STAGE 3] Scanning {len(target_pairs)} candidate pairs across all engines...")

    qualifying_count = 0
    stage3_pivot_ok = 0
    stage4_bottom_ok = 0

    for pair, ticker in target_pairs:
        symbol = pair.symbol

        if symbol in sent_signals:
            continue

        try:
            df_15m = client.fetch_closed_ohlcv(symbol, timeframe="15m", limit=100)
            if len(df_15m) < 35:
                continue

            current_price = pair.current_price

            pivot_res = pivot_engine.evaluate_price_location(df_15m, current_price)
            if not pivot_res.is_buy_eligible:
                continue
            stage3_pivot_ok += 1

            bottom_res = bottom_detector.analyze_bottom(df_15m, current_price)
            if not bottom_res.is_bottom_valid:
                continue
            stage4_bottom_ok += 1
            print(f"   🔎 [CANDIDATE IN BASE] {symbol} (Drop: {bottom_res.drop_from_high_pct}% | Above Pivot: +{pivot_res.distance_pct}%)")

            wall_res = client.fetch_order_book_walls(symbol, depth=30)
            confluence_res = confluence_engine.evaluate(symbol, df_15m, wall_res, pivot_res)

            if confluence_res.status != ConfluenceStatus.APPROVED:
                continue

            change_24h = float(ticker.get("percentage") or 0.0)
            trade_plan = trade_engine.build_trade_plan(
                symbol=symbol,
                entry_price=current_price,
                base_low_price=bottom_res.base_low_price,
                current_atr=bottom_res.current_atr
            )

            message = format_crypto_hand_signal(
                symbol_raw=symbol,
                change_24h=change_24h,
                confluence=confluence_res,
                pivot=pivot_res,
                bottom=bottom_res,
                trade=trade_plan,
                wall=wall_res
            )

            print(f"\n🎯 [QUALIFIED GEM FOUND] 🚀 {symbol}")
            print(f"   • Active Engines: {confluence_res.active_engines_count}/3 ({confluence_res.active_sources})")
            print(f"   • Confidence Score: {confluence_res.confidence_score}%")
            print(f"   • Entry: {trade_plan.entry_price} | SL: {trade_plan.stop_loss_price} (-{trade_plan.stop_loss_distance_pct}%)")
            print(f"   • TP1: {trade_plan.tp1_price} | TP2: {trade_plan.tp2_price} | TP3: {trade_plan.tp3_price}")

            if bot_token and chat_id:
                sent = send_telegram_alert(message, bot_token, chat_id)
                if sent:
                    print("   • Telegram Dispatch: ✅ SUCCESS")
            else:
                print("   • Telegram Dispatch: ℹ️ (No Bot Token set in environment)")

            sent_signals[symbol] = time.time()
            qualifying_count += 1

            if qualifying_count >= 3:
                break

        except Exception:
            continue

    print("\n----------------- SCAN SUMMARY -----------------")
    print(f"🧭 Passed CPR Pivot Stage: {stage3_pivot_ok}")
    print(f"📉 Passed Accumulation Bottom Stage: {stage4_bottom_ok}")
    print(f"👑 Total Approved Signals Broadcasted: {qualifying_count}")
    print("------------------------------------------------")

    save_sent_signals(sent_signals)
    print(f"=== [SCANNER] Scan completed. ===\n")


if __name__ == "__main__":
    main()
