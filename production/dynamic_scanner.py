"""Dynamic MEXC opportunity discovery layer (Phase 10C: High-Recall Opportunity Scanner).
The scanner deliberately separates cheap market discovery from expensive
multi-timeframe signal analysis:
- Fetch all 24h spot tickers in one request.
- Keep liquid USDT pairs above the configured quote-volume floor.
- Rank the first N liquid markets using a fast 15m momentum/volume/range test.
- Return top 40-50 candidates for the existing ProductionAnalyzer.

UPDATED: Optimized for EARLY breakout detection. 
- min_fast_score lowered to 12.0.
- Adaptive spread filter (penalty 0.5-1.0%, reject > 1.0%).
- Rebalanced scoring to favor Volume and Proximity over raw price pumps.
- Conditional penalty for >25% gain only if volume is weak.
"""
from __future__ import annotations
import logging
import re
from dataclasses import dataclass
from typing import Iterable

LOGGER = logging.getLogger(__name__)

_LEVERAGED_SUFFIX = re.compile(r"^(?:2|3|4|5|10|20|25|50|100)L$|^(?:2|3|4|5|10|20|25|50|100)S$", re.I)
_STABLE_BASES = {"USDT", "USDC", "USDE", "FDUSD", "TUSD", "DAI", "USDD", "PYUSD", "USD1"}

@dataclass(frozen=True)
class MarketCandidate:
    symbol: str
    quote_volume_24h: float
    price_change_pct_24h: float
    fast_score: float
    volume_ratio: float | None = None
    momentum_3h_pct: float | None = None
    range_expansion: float | None = None
    breakout_proximity_pct: float | None = None

class DynamicMarketScanner:
    def __init__(
        self,
        client,
        min_quote_volume: float = 1_000_000.0,
        liquidity_universe: int = 200,
        fast_candidates: int = 45,  # Increased to 45
        final_candidates: int = 5,
        fast_candle_limit: int = 48,
        max_spread_pct: float = 0.50,  # <--- تم إرجاع الاسم القديم هنا للتوافق مع runtime.py
        max_spread_pct_hard_reject: float = 1.00, # <--- المتغير الجديد
        min_fast_score: float = 12.0,            # Lowered to 12.0
        blacklist: Iterable[str] | None = None,
    ):
        self.client = client
        self.min_quote_volume = float(min_quote_volume)
        self.liquidity_universe = max(1, int(liquidity_universe))
        self.fast_candidates = max(1, int(fast_candidates))
        self.final_candidates = max(1, int(final_candidates))
        self.fast_candle_limit = max(24, int(fast_candle_limit))
        
        # ربط الاسم القديم بالمتغير الداخلي الجديد
        self.max_spread_pct_optimal = float(max_spread_pct) 
        self.max_spread_pct_hard_reject = float(max_spread_pct_hard_reject)
        
        self.min_fast_score = float(min_fast_score)
        self.blacklist = {
            str(symbol).strip().upper()
            for symbol in (blacklist or ())
            if str(symbol).strip()
        }
    def _symbol_allowed(self, symbol: str) -> bool:
        symbol = symbol.upper().strip()
        if symbol in self.blacklist:
            return False
        if not symbol.endswith("USDT"):
            return False
        base = symbol[:-4]
        if not base or base in _STABLE_BASES:
            return False
        if _LEVERAGED_SUFFIX.search(base):
            return False
        return True

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    def _fast_features(self, symbol: str, ticker: dict) -> MarketCandidate | None:
        try:
            quote_volume = float(ticker.get("quoteVolume", 0) or 0)
            change_24h = float(ticker.get("priceChangePercent", 0) or 0)
        except (TypeError, ValueError):
            return None

        if quote_volume < self.min_quote_volume:
            return None

        try:
            bid = float(ticker.get("bidPrice", 0) or 0)
            ask = float(ticker.get("askPrice", 0) or 0)
            mid = (bid + ask) / 2.0
            spread = ((ask - bid) / mid * 100.0) if bid > 0 and ask > 0 and mid > 0 else None
        except (TypeError, ValueError):
            spread = None

        # MODIFIED: Adaptive Spread Filter
        if spread is not None and spread > self.max_spread_pct_hard_reject:
            return None  # Hard reject only if spread > 1.0%
        
        spread_penalty = 0.0
        if spread is not None and spread > self.max_spread_pct_optimal:
            # Soft penalty: deduct points instead of rejecting
            spread_penalty = (spread - self.max_spread_pct_optimal) * 15.0

        candles = self.client.klines(
            symbol, "15m", limit=self.fast_candle_limit, closed=True
        )
        if len(candles) < 25:
            return None

        closes = [c.close for c in candles]
        volumes = [c.volume for c in candles]
        ranges = [max(0.0, c.high - c.low) for c in candles]
        price = closes[-1]
        if price <= 0:
            return None

        prior_close = closes[-13]
        momentum_3h = (price / prior_close - 1.0) * 100.0 if prior_close > 0 else 0.0
        
        avg_volume = sum(volumes[-21:-1]) / 20.0
        volume_ratio = volumes[-1] / avg_volume if avg_volume > 0 else 0.0
        
        avg_range = sum(ranges[-21:-1]) / 20.0
        range_expansion = ranges[-1] / avg_range if avg_range > 0 else 0.0
        
        recent_high = max(closes[-21:])
        proximity = ((recent_high - price) / price) * 100.0 if price else 999.0

        # MODIFIED: Rebalanced 100-point fast opportunity score for EARLY detection
        score = 0.0
        
        # 1. Volume Ratio (King of early breakouts) - Max 30 points
        score += self._clamp((volume_ratio - 1.0) / 1.5, 0.0, 2.0) * 30.0
        
        # 2. Breakout Proximity (Reward tight consolidation near highs) - Max 25 points
        if proximity <= 2.0:
            score += 25.0
        elif proximity <= 5.0:
            score += 15.0
            
        # 3. 3h Momentum (Reduced weight to avoid chasing) - Max 30 points
        score += self._clamp(momentum_3h / 4.0, -1.0, 1.5) * 20.0
        
        # 4. 24h Change (Baseline check, reduced weight) - Max 22.5 points
        score += self._clamp(change_24h / 15.0, -1.0, 1.5) * 15.0
        
        # 5. Range Expansion - Max 15 points
        score += self._clamp((range_expansion - 1.0) / 1.5, 0.0, 1.5) * 10.0

        # Apply soft spread penalty
        score -= spread_penalty

        # MODIFIED: Conditional penalty for parabolic moves ONLY if volume doesn't support it
        # This allows "Active Breakouts" with strong volume to pass without penalty
        if change_24h > 25.0 and volume_ratio < 2.0:
            score -= min(15.0, (change_24h - 25.0) * 0.5)

        return MarketCandidate(
            symbol=symbol,
            quote_volume_24h=quote_volume,
            price_change_pct_24h=change_24h,
            fast_score=round(max(0.0, min(100.0, score)), 3),
            volume_ratio=round(volume_ratio, 4),
            momentum_3h_pct=round(momentum_3h, 4),
            range_expansion=round(range_expansion, 4),
            breakout_proximity_pct=round(proximity, 4),
        )

    def discover(self) -> list[MarketCandidate]:
        tickers = self.client.ticker_24h_all()
        liquid = []
        for ticker in tickers:
            if not isinstance(ticker, dict):
                continue
            symbol = str(ticker.get("symbol", "")).upper()
            if not self._symbol_allowed(symbol):
                continue
            try:
                volume = float(ticker.get("quoteVolume", 0) or 0)
            except (TypeError, ValueError):
                continue
            if volume >= self.min_quote_volume:
                liquid.append((symbol, volume, ticker))

        liquid.sort(key=lambda row: row[1], reverse=True)
        universe = liquid[: self.liquidity_universe]
        
        LOGGER.info(
            "Dynamic scanner liquidity universe=%d eligible=%d min_quote_volume=%.0f",
            len(universe), len(liquid), self.min_quote_volume,
        )

        ranked: list[MarketCandidate] = []
        for symbol, _, ticker in universe:
            try:
                candidate = self._fast_features(symbol, ticker)
                if candidate is None:
                    continue
                
                # MODIFIED: Early Breakout Bypass
                # Allow coins with score < 12 IF they show strong early accumulation signs
                is_early_breakout = (
                    candidate.volume_ratio is not None and candidate.volume_ratio >= 1.8 and
                    candidate.breakout_proximity_pct is not None and candidate.breakout_proximity_pct <= 2.5
                )
                
                if candidate.fast_score >= self.min_fast_score or is_early_breakout:
                    ranked.append(candidate)
                    
            except Exception as exc:
                LOGGER.warning("Fast scan skipped %s: %s", symbol, exc)

        # Sort by score first, then by volume as a tie-breaker
        ranked.sort(key=lambda x: (x.fast_score, x.quote_volume_24h), reverse=True)
        result = ranked[: self.fast_candidates]
        
        LOGGER.info(
            "Dynamic scanner fast_screen=%d selected=%d top=%s",
            len(universe), len(result),
            ",".join(c.symbol for c in result[: self.final_candidates]),
        )
        return result
