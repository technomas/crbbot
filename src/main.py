import asyncio
import time
from typing import List, Optional
from src.exchange.mexc_client import MEXCClient
from src.scanner.universe import UniverseScanner
from src.models import Candle, SignalLevel, SignalResult
from src.logger import logger
from src.config import settings

# Analysis Engines
from src.analysis.market_structure import MarketStructureEngine
from src.analysis.bottom_detection import BottomDetector
from src.analysis.volume import VolumeEngine
from src.analysis.momentum import MomentumEngine
from src.analysis.liquidity import LiquidityEngine
from src.analysis.breakout import BreakoutEngine

# Strategy Engines
from src.strategy.scoring import ScoringEngine
from src.strategy.signal_validator import SignalValidator
from src.strategy.risk_management import RiskManager

# Services
from src.services.telegram import TelegramService
from src.services.state import StateManager


class SignalOrchestrator:
    def __init__(self):
        self.mexc = MEXCClient()
        self.universe_scanner = UniverseScanner(self.mexc)
        self.telegram = TelegramService()
        self.state_manager = StateManager()

        # Engines
        self.structure_engine = MarketStructureEngine(left_bars=3, right_bars=2)
        self.bottom_detector = BottomDetector()
        self.volume_engine = VolumeEngine()
        self.momentum_engine = MomentumEngine()
        self.liquidity_engine = LiquidityEngine()
        self.breakout_engine = BreakoutEngine()

        # Strategy
        self.scoring_engine = ScoringEngine()
        self.validator = SignalValidator()
        self.risk_manager = RiskManager()

    async def fetch_candles(self, symbol: str, interval: str, limit: int = 300) -> Optional[List[Candle]]:
        """Fetches candles with error handling. Returns None on failure."""
        try:
            candles = await self.mexc.get_klines(symbol, interval, limit=limit)
            if len(candles) < 50:
                logger.warning(f"[DATA] Insufficient data for {symbol} {interval}: {len(candles)} candles")
                return None
            return candles
        except Exception as e:
            logger.error(f"[DATA] Failed to fetch {symbol} {interval}: {e}")
            return None

    async def analyze_symbol(self, symbol: str) -> Optional[SignalResult]:
        """
        Full analysis pipeline for a single symbol.
        Returns SignalResult or None if data unavailable.
        """
        logger.info(f"[ANALYSIS] Analyzing {symbol}...")
        start_time = time.time()

        # 1. Fetch multi-timeframe data
        h4_candles = await self.fetch_candles(symbol, "4h", limit=300)
        h1_candles = await self.fetch_candles(symbol, "1h", limit=300)
        m15_candles = await self.fetch_candles(symbol, "15m", limit=300)

        if not all([h4_candles, h1_candles, m15_candles]):
            logger.warning(f"[ANALYSIS] Insufficient data for {symbol}. Skipping.")
            return None

        # 2. Run Market Structure on each timeframe
        h4_structure = self.structure_engine.analyze(h4_candles)
        h1_structure = self.structure_engine.analyze(h1_candles)
        m15_structure = self.structure_engine.analyze(m15_candles)

        # 3. Run Bottom Detection on 1H (primary transition timeframe)
        bottom_analysis = self.bottom_detector.analyze(h1_candles, h1_structure)

        # 4. Run Breakout detection on 15M
        breakout_result = self.breakout_engine.analyze(m15_candles, m15_structure)

        # 5. Calculate current price (last closed candle)
        current_price = m15_candles[-2].close if len(m15_candles) >= 2 else m15_candles[-1].close

        # 6. Calculate Risk/Reward
        trade_setup = self.risk_manager.calculate_trade_levels(
            m15_candles, m15_structure, current_price
        )

        # 7. Score the opportunity
        scoring_input = {
            "bottom_analysis": bottom_analysis,
            "breakout_result": breakout_result,
            "h4_structure": h4_structure,
            "h1_structure": h1_structure,
            "m15_structure": m15_structure,
        }
        score, reasons = self.scoring_engine.calculate_score(scoring_input)

        # 8. Build preliminary signal
        signal = SignalResult(
            symbol=symbol,
            level=SignalLevel.NO_SIGNAL,  # Will be updated by validator
            score=score,
            setup_type=self._determine_setup_type(bottom_analysis, breakout_result),
            trade_setup=trade_setup,
            bottom_confidence=bottom_analysis.confidence_level,
            reasons=reasons,
            risks=[],
        )

        # 9. Validate and finalize signal
        validated_signal = self.validator.validate(
            signal, h4_structure, m15_candles, trade_setup, current_price
        )

        elapsed = time.time() - start_time
        logger.info(f"[ANALYSIS] {symbol} completed in {elapsed:.2f}s -> {validated_signal.level.value}")

        return validated_signal

    def _determine_setup_type(self, bottom_analysis, breakout_result) -> str:
        """Determines the setup type description."""
        if bottom_analysis.liquidity_sweep and bottom_analysis.reclaim:
            return "Liquidity Sweep + Reclaim"
        if bottom_analysis.structure_shift and bottom_analysis.momentum_shift:
            return "Early Bullish Transition"
        if breakout_result.is_genuine_breakout:
            return "Breakout Confirmation"
        if bottom_analysis.higher_low:
            return "Higher Low Formation"
        return "Multi-Factor Bottom Setup"

    async def run_scan(self):
        """Main execution loop."""
        logger.info("=" * 60)
        logger.info("MEXC SPOT Signal Scanner - Starting Full Scan")
        logger.info("=" * 60)

        scan_start = time.time()
        stats = {
            "universe_size": 0,
            "eligible_symbols": 0,
            "analyzed_symbols": 0,
            "rejected_symbols": 0,
            "candidate_count": 0,
            "signal_count": 0,
            "sent_count": 0,
            "errors": 0,
        }

        try:
            # 1. Get universe
            universe = await self.universe_scanner.get_universe()
            stats["universe_size"] = len(universe)
            stats["eligible_symbols"] = len(universe)

            if not universe:
                logger.warning("[SCAN] No eligible symbols found. Exiting.")
                return

            # 2. Analyze top symbols
            signals_to_send = []

            for symbol in universe:
                try:
                    signal = await self.analyze_symbol(symbol)
                    stats["analyzed_symbols"] += 1

                    if signal is None:
                        stats["rejected_symbols"] += 1
                        continue

                    if signal.level == SignalLevel.NO_SIGNAL:
                        stats["rejected_symbols"] += 1
                        continue

                    stats["candidate_count"] += 1

                    # Check cooldown before sending
                    if not self.state_manager.should_send_signal(
                        symbol, signal.level.value, cooldown_hours=4
                    ):
                        logger.info(f"[STATE] {symbol} in cooldown. Skipping send.")
                        continue

                    signals_to_send.append(signal)

                except Exception as e:
                    logger.error(f"[ERROR] Failed to analyze {symbol}: {e}")
                    stats["errors"] += 1
                    continue

            # 3. Sort by score and send top signals
            signals_to_send.sort(key=lambda s: s.score, reverse=True)
            max_signals = settings.top_symbols_count  # Can be configured separately

            for signal in signals_to_send[:max_signals]:
                success = await self.telegram.send_signal(signal)
                if success:
                    stats["sent_count"] += 1
                    stats["signal_count"] += 1
                    self.state_manager.record_signal_sent(symbol, signal.level.value)

            # 4. Final summary
            elapsed = time.time() - scan_start
            logger.info("=" * 60)
            logger.info("SCAN COMPLETE")
            logger.info(f"  Universe Size:      {stats['universe_size']}")
            logger.info(f"  Eligible Symbols:   {stats['eligible_symbols']}")
            logger.info(f"  Analyzed Symbols:   {stats['analyzed_symbols']}")
            logger.info(f"  Rejected Symbols:   {stats['rejected_symbols']}")
            logger.info(f"  Candidates Found:   {stats['candidate_count']}")
            logger.info(f"  Signals Generated:  {stats['signal_count']}")
            logger.info(f"  Signals Sent:       {stats['sent_count']}")
            logger.info(f"  Errors:             {stats['errors']}")
            logger.info(f"  Total Time:         {elapsed:.2f}s")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"[ERROR] Fatal error during scan: {e}", exc_info=True)
        finally:
            await self.mexc.close()
            await self.telegram.close()


async def main():
    orchestrator = SignalOrchestrator()
    await orchestrator.run_scan()


if __name__ == "__main__":
    asyncio.run(main())
