"""Production CLI and GitHub Action runner for MEXC SPOT Signal Scanner.
Implements multi-timeframe pipeline (4H -> 1H -> 15M), spread check, and dual-path execution:
- PRE-BREAKOUT WATCH (Watchlist alerting)
- CONFIRMED SPOT SIGNAL (Approved trade execution alerting)
"""

from __future__ import annotations
import sys
import os
import json
import time
from typing import List, Set
from src.config import config
from src.data.mexc_client import MexcClient
from src.strategy.signal_engine import SignalEngine
from src.models import SignalStatus, SignalReport
from src.telegram.notifier import TelegramNotifier
from src.logger import logger

SENT_SIGNALS_FILE = ".sent_signals.json"


def load_sent_signals() -> Set[str]:
    """Loads previously transmitted signal hashes to prevent hourly duplicate spam."""
    if os.path.exists(SENT_SIGNALS_FILE):
        try:
            with open(SENT_SIGNALS_FILE, "r") as f:
                data = json.load(f)
                return set(data)
        except Exception:
            return set()
    return set()


def save_sent_signal(signal_hash: str) -> None:
    """Appends newly transmitted signal hash to deduplication registry."""
    sent = load_sent_signals()
    sent.add(signal_hash)
    trimmed = list(sent)[-200:]
    try:
        with open(SENT_SIGNALS_FILE, "w") as f:
            json.dump(trimmed, f)
    except Exception as e:
        logger.warning(f"Could not persist sent signal hash: {e}")


def run_production_scan() -> int:
    """Executes a full scanning pass over MEXC Spot USDT pairs."""
    start_time = time.time()
    logger.info("=" * 60)
    logger.info("Starting MEXC SPOT Quantitative Multi-Timeframe Signal Scanner")
    logger.info(f"Target: Top {config.scanner.top_symbols_count} SPOT USDT pairs")
    logger.info(f"Timeframes: Macro={config.timeframes.macro}, Confirmation={config.timeframes.confirmation}, Entry={config.timeframes.entry}")
    logger.info("=" * 60)

    client = MexcClient()
    notifier = TelegramNotifier()
    sent_hashes = load_sent_signals()

    markets = client.get_top_spot_usdt_symbols(limit=config.scanner.top_symbols_count)
    if not markets:
        logger.error("No active MEXC spot markets retrieved. Exiting scan.")
        return 1

    approved_signals: List[SignalReport] = []
    watch_candidates: List[SignalReport] = []
    scanned_count = 0
    rejected_count = 0

    for idx, item in enumerate(markets, 1):
        symbol = item["symbol"]
        spread_pct = item.get("spread_pct")
        logger.info(f"[{idx}/{len(markets)}] Evaluating {symbol} (24h Vol: ${item['quote_volume']:,.0f}, Spread: {spread_pct or 0.0:.2f}%)...")

        try:
            # 1. Fetch closed candles for 4H Macro Context (up to 150 closed candles for full 25-day cycle)
            df_4h = client.fetch_closed_ohlcv(
                symbol=symbol,
                timeframe=config.timeframes.macro,
                limit=150,
                allow_gaps=True,
            )

            # 2. Fetch closed candles for 1H Intermediate Confirmation
            df_1h = client.fetch_closed_ohlcv(
                symbol=symbol,
                timeframe=config.timeframes.confirmation,
                limit=150,
                allow_gaps=True,
            )

            # 3. Fetch closed candles for 15M Entry Setup & Backtest Evaluation
            df_15m = client.fetch_closed_ohlcv(
                symbol=symbol,
                timeframe=config.timeframes.entry,
                limit=config.backtest.evaluation_candles + config.backtest.warmup_candles,
                allow_gaps=True,
            )

            if df_15m is None or len(df_15m) < 150:
                logger.warning(f"Skipping {symbol}: Insufficient closed 15M candles.")
                rejected_count += 1
                continue

            # Evaluate through MEXC Rocket Transition Detector v3.0 Engine
            report = SignalEngine.evaluate_rocket_symbol(
                symbol=symbol,
                df_entry=df_15m,
                df_conf=df_1h,
                df_macro=df_4h,
                bid_ask_spread_pct=spread_pct,
                run_backtest=True,
            )

            # If rejected by Rocket Transition, evaluate standard trend-breakout path
            if report.status == SignalStatus.REJECTED:
                standard_rep = SignalEngine.evaluate_symbol(
                    symbol=symbol,
                    df_entry=df_15m,
                    df_conf=df_1h,
                    df_macro=df_4h,
                    bid_ask_spread_pct=spread_pct,
                    run_backtest=True,
                )
                if standard_rep.status in (SignalStatus.APPROVED, SignalStatus.PRE_BREAKOUT_WATCH):
                    report = standard_rep

            scanned_count += 1

            if report.status == SignalStatus.APPROVED:
                # Deduplication Check
                if report.signal_hash and report.signal_hash in sent_hashes:
                    logger.info(f"🔁 SKIP_DUPLICATE: Signal {symbol} (hash: {report.signal_hash}) already sent recently.")
                    continue

                logger.info(f"🎉 APPROVED SIGNAL DETECTED: {symbol} (Score: {report.score.total_score}/100)")
                approved_signals.append(report)

                if not config.scanner.dry_run:
                    sent_ok = notifier.send_signal(report)
                    if sent_ok and report.signal_hash:
                        save_sent_signal(report.signal_hash)
                        sent_hashes.add(report.signal_hash)

            elif report.status == SignalStatus.PRE_BREAKOUT_WATCH:
                score_val = (
                    report.rocket_score.total_score
                    if report.rocket_score
                    else (report.pre_breakout.accumulation_evidence_score if report.pre_breakout else report.score.total_score)
                )
                logger.info(f"👀 PRE-BREAKOUT WATCH: {symbol} (Rocket Score: {score_val:.0f}/100)")
                watch_candidates.append(report)

                watch_hash = f"watch_{symbol}_{int(time.time() // 7200)}"
                if watch_hash not in sent_hashes and not config.scanner.dry_run:
                    sent_ok = notifier.send_signal(report)
                    if sent_ok:
                        save_sent_signal(watch_hash)
                        sent_hashes.add(watch_hash)

            elif report.status == SignalStatus.WAITING_CONFIRMATION:
                logger.info(f"⏳ WAITING CONFIRMATION: {symbol} - {report.decision_reason}")
            else:
                rejected_count += 1
                if notifier.is_configured and config.telegram.send_rejected_reasons:
                    notifier.send_rejection_log(symbol, report.decision_reason, report.score.total_score)

            time.sleep(config.scanner.rate_limit_delay_ms / 1000.0)

        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}")
            rejected_count += 1
            continue

    elapsed = round(time.time() - start_time, 2)
    logger.info("=" * 60)
    logger.info(f"Scan completed in {elapsed}s.")
    logger.info(
        f"Total Scanned: {scanned_count} | Approved: {len(approved_signals)} | "
        f"Watch: {len(watch_candidates)} | Rejected: {rejected_count}"
    )
    logger.info("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(run_production_scan())
