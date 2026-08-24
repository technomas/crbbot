"""Small, deterministic production signal pipeline.

The pipeline is intentionally recommendation-only: it has no order client,
private credentials, leverage, futures or short-side code.
"""
from dataclasses import dataclass, asdict
from types import SimpleNamespace
from datetime import datetime, timezone
import logging

from data.market_data import MarketDataManager
from data.validation import normalize_candles
from strategy.mtf import analyze_multi_timeframe
from strategy.scoring import ScoringEngine
from strategy.risk_engine import TradePlanEngine
from strategy.signal_assembly import build_final_signal

log = logging.getLogger(__name__)


@dataclass
class SignalResult:
    symbol: str
    approved: bool
    score: float = 0
    confidence: float = 0
    grade: str = "REJECT"
    decision: str = "REJECTED"
    trade_plan: dict | None = None
    reasons: list | None = None
    warnings: list | None = None

    def to_dict(self):
        return asdict(self)


def _values(candles):
    return {
        "highs": [c.high for c in candles],
        "lows": [c.low for c in candles],
        "closes": [c.close for c in candles],
        "volumes": [c.volume for c in candles],
    }


class SignalPipeline:
    TIMEFRAMES = ("15m", "1h", "4h", "1d", "1w")

    def __init__(self, market_data_manager=None, scoring_engine=None, risk_engine=None):
        self.market_data = market_data_manager or MarketDataManager()
        self.scoring_engine = scoring_engine or ScoringEngine()
        self.risk_engine = risk_engine or TradePlanEngine()

    def analyze_symbol(self, symbol):
        try:
            raw = self.market_data.get_klines_all_timeframes(symbol)
            candles = {tf: normalize_candles(rows) for tf, rows in raw.items() if rows}
            mtf_input = {tf.upper(): _values(cs) for tf, cs in candles.items()}
            mtf = analyze_multi_timeframe(mtf_input)
            last = candles.get("1h") or candles.get("15m") or next(iter(candles.values()))
            closes = [c.close for c in last]
            volumes = [c.volume for c in last]
            price = closes[-1]
            prev = closes[-2] if len(closes) > 1 else price
            avg_volume = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
            atr = sum(abs(c.high - c.low) for c in last[-14:]) / min(14, len(last))
            data = SimpleNamespace(
                symbol=symbol, current_price=price,
                btc_trend=None, btc_dominance_change_24h=None, fear_greed=None,
                open_interest_change_24h=None, funding_rate=None, liquidations_24h=None,
                quote_volume_24h=None, spread=None, listing_days=None,
                relative_volume=(volumes[-1] / avg_volume if avg_volume else None),
                obv_trend="BULLISH" if price >= prev else "BEARISH",
                atr_percent=(atr / price * 100 if price else None), atr=atr,
                risk_reward_tp1=None, higher_high=None, higher_low=None,
                ema_fast={}, ema_slow={}, rsi={}, macd_hist={}, stoch_k={},
                extra={"mtf_result": mtf.to_dict()},
            )
            score = self.scoring_engine.evaluate_signal(data)
            final = build_final_signal(score, data, self.risk_engine)
            return SignalResult(symbol, final.approved, final.score, final.confidence,
                                final.grade, final.decision, final.trade_plan,
                                final.reasons, final.warnings)
        except Exception as exc:
            log.exception("pipeline failure for %s", symbol)
            return SignalResult(symbol, False, warnings=[f"analysis failed: {exc}"])