"""
Main Execution Scanner Pipeline.
Executes a single end-to-end scanning pass across the MEXC Spot Universe.
Includes 4-hour stateful deduplication.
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
from src.telegram.broadcaster import format_crypto_hand_signal, send_telegram_alert

STATE_FILE = "data/sent_signals.json"
DEDUPLICATION_WINDOW_SECONDS = 4 * 3600  # 4 ساعات منع تكرار


def load_sent_signals() -> Dict[str, float]:
    """Loads previously sent signals and cleans up expired ones."""
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        now = time.time()
        # تصفية الإشارات التي مر عليها أكثر من 4 ساعات
        return {k: v for k, v in data.items() if (now - v) < DEDUPLICATION_WINDOW_SECONDS}
    except Exception:
        return {}


def save_sent_signals(state: Dict[str, float]) -> None:
    """Saves the state file."""
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def main():
    print("=== [SCANNER] Starting MEXC Spot Confluence Scan ===")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    min_volume = float(os.getenv("MIN_24H_VOLUME", "250000.0"))

    # تهيئة المحركات
    universe_mgr = UniverseManager(UniverseFilterConfig(min_24h_volume_usd=min_volume))
    client = MexcSpotClient()
    pivot_engine = PivotEngine()
    bottom_detector = BottomDetector()
    confluence_engine = ConfluenceEngine()
    trade_engine = TradeMechanicsEngine()

    sent_signals = load_sent_signals()

    try:
        # جلب جميع الأسعار من المنصة
        tickers = client.exchange.fetch_tickers()
    except Exception as exc:
        print(f"[Error] Failed to fetch tickers from MEXC: {exc}")
        return

    qualifying_count = 0

    for symbol, ticker in tickers.items():
        # 1. تصفية العملات المؤهلة
        pair = universe_mgr.evaluate_ticker(ticker)
        if not pair.is_qualified:
            continue

        # 2. فحص منع التكرار (4 ساعات)
        if symbol in sent_signals:
            continue

        try:
            # 3. جلب الشموع المغلقة على فريم 15 دقيقة
            df_15m = client.fetch_closed_ohlcv(symbol, timeframe="15m", limit=50)
            if len(df_15m) < 40:
                continue

            current_price = pair.current_price

            # 4. فحص المنطقة المحورية
            pivot_res = pivot_engine.evaluate_price_location(df_15m, current_price)
            if not pivot_res.is_buy_eligible:
                continue

            # 5. فحص قاع التجميع والتقلب
            bottom_res = bottom_detector.analyze_bottom(df_15m, current_price)
            if not bottom_res.is_bottom_valid:
                continue

            # 6. جلب جدران السيولة في دفتر الأوامر
            wall_res = client.fetch_order_book_walls(symbol, depth=30)

            # 7. مصفوفة المحركات الثلاثة (قاعدة 2 من 3 محركات)
            confluence_res = confluence_engine.evaluate(symbol, df_15m, wall_res, pivot_res)
            if confluence_res.status != ConfluenceStatus.APPROVED:
                continue

            # 8. بناء خطة التداول الدقيقة
            change_24h = float(ticker.get("percentage") or 0.0)
            trade_plan = trade_engine.build_trade_plan(
                symbol=symbol,
                entry_price=current_price,
                base_low_price=bottom_res.base_low_price,
                current_atr=bottom_res.current_atr
            )

            # 9. صياغة وبث رسالة التلجرام
            message = format_crypto_hand_signal(
                symbol_raw=symbol,
                change_24h=change_24h,
                confluence=confluence_res,
                pivot=pivot_res,
                bottom=bottom_res,
                trade=trade_plan,
                wall=wall_res
            )

            print(f"🚀 [SIGNAL DETECTED] {symbol} | Confidence: {confluence_res.confidence_score}%")
            if bot_token and chat_id:
                send_telegram_alert(message, bot_token, chat_id)
            else:
                print(message)

            # تسجيل الإشارة لمنع تكرارها
            sent_signals[symbol] = time.time()
            qualifying_count += 1

            # الالتزام بحد أقصى 3 صفقات في الدورة الواحدة
            if qualifying_count >= 3:
                break

        except Exception as err:
            print(f"[Warning] Error analyzing {symbol}: {err}")
            continue

    save_sent_signals(sent_signals)
    print(f"=== [SCANNER] Scan completed. Signals broadcasted: {qualifying_count} ===")


if __name__ == "__main__":
    main()