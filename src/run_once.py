"""
Main Execution Scanner Pipeline with Interactive Funnel Telemetry.
Enhanced with Dynamic Timeframe Horizons and Real-Time Diagnostic Logging.
"""

import json
import os
import time
from typing import Dict, Any

from src.data.universe import UniverseManager, UniverseFilterConfig
from src.data.mexc_client import MexcSpotClient
from src.strategy.pivot_engine import PivotEngine
from src.strategy.bottom_detector import BottomDetector
from src.strategy.confluence_engine import ConfluenceEngine, ConfluenceStatus
from src.strategy.trade_mechanics import TradeMechanicsEngine
from src.strategy.timeframe_engine import DynamicTimeframeEngine
from src.telegram.broadcaster import format_crypto_hand_signal, send_telegram_alert

STATE_FILE = "data/sent_signals.json"
DEDUPLICATION_WINDOW_SECONDS = 4 * 3600


def load_sent_signals() -> Dict[str, float]:
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        now = time.time()
        return {k: v for k, v in data.items() if (now - v) < DEDUPLICATION_WINDOW_SECONDS}
    except Exception:
        return {}


def save_sent_signals(state: Dict[str, float]) -> None:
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
    bottom_detector = BottomDetector(max_base_expansion_pct=16.0)
    confluence_engine = ConfluenceEngine()
    trade_engine = TradeMechanicsEngine()
    timeframe_engine = DynamicTimeframeEngine()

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

    # فحص أفضل 75 زوجاً مؤهلاً
    qualified_pairs.sort(key=lambda x: x[0].volume_24h_usd, reverse=True)
    target_pairs = qualified_pairs[:75]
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

            # فحص المنطقة المحورية CPR
            pivot_res = pivot_engine.evaluate_price_location(df_15m, current_price)
            if not pivot_res.is_buy_eligible:
                continue
            stage3_pivot_ok += 1

            # فحص قاع التجميع
            bottom_res = bottom_detector.analyze_bottom(df_15m, current_price)
            if not bottom_res.is_bottom_valid:
                continue
            stage4_bottom_ok += 1

            # فحص المحركات الثلاثة (قاعدة 2 من 3)
            wall_res = client.fetch_order_book_walls(symbol, depth=30)
            confluence_res = confluence_engine.evaluate(symbol, df_15m, wall_res, pivot_res)

            print(f"   🔎 [EVALUATING] {symbol} | CPR: OK (+{pivot_res.distance_pct}%) | Bottom: OK | Engines: {confluence_res.active_engines_count}/3 ({confluence_res.active_sources})")

            if confluence_res.status != ConfluenceStatus.APPROVED:
                continue

            rolling_24h = getattr(pair, "rolling_24h_change_pct", float(ticker.get("percentage") or 0.0))
            utc_daily = getattr(pair, "utc_daily_change_pct", rolling_24h)

            trade_plan = trade_engine.build_trade_plan(
                symbol=symbol,
                entry_price=current_price,
                base_low_price=bottom_res.base_low_price,
                current_atr=bottom_res.current_atr
            )

            tf_res = timeframe_engine.evaluate_horizon(
                current_price=current_price,
                tp1_price=trade_plan.tp1_price,
                df_15m=df_15m,
                current_atr_15m=bottom_res.current_atr
            )

            message = format_crypto_hand_signal(
                symbol_raw=symbol,
                confluence=confluence_res,
                pivot=pivot_res,
                bottom=bottom_res,
                trade=trade_plan,
                wall=wall_res,
                rolling_24h_change=rolling_24h,
                utc_daily_change=utc_daily,
                tf_analysis=tf_res
            )

            print(f"\n🎯 [QUALIFIED GEM FOUND] 🚀 {symbol}")
            print(f"   • Engines: {confluence_res.active_engines_count}/3 ({confluence_res.active_sources})")
            print(f"   • Expected Horizon: {tf_res.expected_horizon.value}")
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

        except Exception as err:
            continue

    print("\n----------------- SCAN SUMMARY -----------------")
    print(f"🧭 Passed CPR Pivot Stage: {stage3_pivot_ok}")
    print(f"📉 Passed Accumulation Bottom Stage: {stage4_bottom_ok}")
    print(f"👑 Total Approved Signals: {qualifying_count}")
    print("------------------------------------------------")

    save_sent_signals(sent_signals)
    print(f"=== [SCANNER] Scan completed. Signals broadcasted: {qualifying_count} ===\n")


if __name__ == "__main__":
    main()
