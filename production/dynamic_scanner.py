"""Dynamic MEXC opportunity discovery layer (Phase 10C: High-Recall Opportunity Scanner).
The scanner deliberately separates cheap market discovery from expensive
multi-timeframe signal analysis:
- Fetch all 24h spot tickers in one request.
- Keep liquid USDT pairs above the configured discovery floor.
- Rank the first N liquid markets using a fast 15m momentum/volume/range test.
- Return top 45 candidates for the existing ProductionAnalyzer.

UPDATED: Optimized for EARLY breakout detection.
- Fast screening uses a lower recall-oriented threshold plus an accumulation bypass.
- Spread and marginal liquidity are scored as friction, not automatic opportunity rejects.
- Rebalanced scoring explicitly rewards volume, consolidation, and breakout proximity.
- Conditional penalty for >25% gain only if volume is weak.
"""
from __future__ import annotations
import logging
import re
from dataclasses import dataclass
from typing import Iterable

LOGGER = logging.getLogger(__name__)

_LEVERAGED_SUFFIX = re.compile(
    r"(?:2|3|4|5|10|20|25|50|100)(?:L|S)$", re.I
)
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
    consolidation_ratio: float | None = None
    volume_trend_ratio: float | None = None
    accumulation_score: float | None = None
    signal_tier: str = "STANDARD"
    position_size_multiplier: float = 1.0

class DynamicMarketScanner:
    def __init__(
        self,
        client,
        min_quote_volume: float = 1_000_000.0,
        liquidity_universe: int = 200,
        fast_candidates: int = 45,          # تم التعديل من 30 إلى 45
        final_candidates: int = 5,
        fast_candle_limit: int = 48,
        max_spread_pct: float = 0.50,       # محفوظ للتوافق مع runtime.py
        min_fast_score: float = 8.0,        # discovery floor only; deep risk gates remain unchanged
        min_discovery_quote_volume: float | None = None,
        blacklist: Iterable[str] | None = None,
    ):
        self.client = client
        self.min_quote_volume = float(min_quote_volume)
        self.liquidity_universe = max(1, int(liquidity_universe))
        self.fast_candidates = max(1, int(fast_candidates))
        self.final_candidates = max(1, int(final_candidates))
        self.fast_candle_limit = max(24, int(fast_candle_limit))
        self.max_spread_pct = float(max_spread_pct)
        self.min_fast_score = float(min_fast_score)
        # A lower floor improves recall for young markets whose 24h volume is
        # still forming.  It is only a discovery floor; standard liquidity is
        # still represented by min_quote_volume and final execution gates are
        # unchanged.
        self.min_discovery_quote_volume = max(
            100_000.0,
            float(
                min_discovery_quote_volume
                if min_discovery_quote_volume is not None
                else self.min_quote_volume * 0.25
            ),
        )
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

        # This is the cheap discovery floor. Coins below the standard
        # liquidity floor can still be discovered, but only the leading-setup
        # gate in discover() can promote them to deep analysis.
        if quote_volume < self.min_discovery_quote_volume:
            return None

        try:
            bid = float(ticker.get("bidPrice", 0) or 0)
            ask = float(ticker.get("askPrice", 0) or 0)
            mid = (bid + ask) / 2.0
            spread = ((ask - bid) / mid * 100.0) if bid > 0 and ask > 0 and mid > 0 else None
        except (TypeError, ValueError):
            spread = None

        # A wide spread is execution friction, not proof that the setup is bad.
        # Keep the penalty bounded so strong accumulation can still be ranked.
        spread_penalty = 0.0
        if spread is not None and spread > self.max_spread_pct:
            spread_penalty = self._clamp(
                (spread - self.max_spread_pct) * 15.0, 0.0, 30.0
            )

        candles = self.client.klines(
            symbol, "15m", limit=self.fast_candle_limit, closed=True
        )
        if len(candles) < 24:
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

        # Detect gradual accumulation as well as a single-candle volume spike.
        # Recent 4-candle average versus the preceding 12-candle average is a
        # deliberately simple, low-cost leading indicator.
        recent_volume_avg = sum(volumes[-5:-1]) / 4.0
        prior_volume_avg = sum(volumes[-17:-5]) / 12.0
        volume_trend_ratio = (
            recent_volume_avg / prior_volume_avg if prior_volume_avg > 0 else 0.0
        )

        avg_range = sum(ranges[-21:-1]) / 20.0
        range_expansion = ranges[-1] / avg_range if avg_range > 0 else 0.0
        baseline_range = sum(ranges[-21:-7]) / 14.0
        consolidation_range = sum(ranges[-7:-1]) / 6.0
        consolidation_ratio = (
            consolidation_range / baseline_range if baseline_range > 0 else 1.0
        )

        recent_high = max(closes[-21:])
        proximity = ((recent_high - price) / price) * 100.0 if price else 999.0

        # Rebalanced 100-point discovery score. This is NOT a BUY score; it
        # only decides which markets deserve expensive deep analysis. Leading
        # volume/accumulation and breakout proximity dominate confirmation.
        score = 0.0
        score += self._clamp((volume_ratio - 1.0) / 1.5, 0.0, 1.0) * 25.0
        score += self._clamp((volume_trend_ratio - 1.0) / 0.6, 0.0, 1.0) * 15.0
        if proximity <= 2.0:
            score += 20.0
        elif proximity <= 5.0:
            score += 14.0
        elif proximity <= 8.0:
            score += 7.0
        score += self._clamp((1.15 - consolidation_ratio) / 0.45, 0.0, 1.0) * 15.0
        score += self._clamp((range_expansion - 1.0) / 1.5, 0.0, 1.0) * 10.0
        score += self._clamp(momentum_3h / 4.0, -1.0, 1.0) * 7.0
        score += self._clamp(change_24h / 15.0, -1.0, 1.0) * 8.0

        score -= spread_penalty

        # Do not punish a genuine high-volume breakout merely because it has
        # already moved. Only weak-volume parabolic moves receive a bounded
        # late-chase penalty.
        if change_24h > 25.0 and volume_ratio < 2.0 and volume_trend_ratio < 1.5:
            score -= min(10.0, (change_24h - 25.0) * 0.35)

        # 0-100 diagnostic score for the strength of the leading setup. It is
        # kept separate from the fast score so audit logs can explain why a
        # candidate received Tier 2 treatment.
        accumulation_score = self._clamp(
            (volume_ratio - 1.0) * 30.0
            + (volume_trend_ratio - 1.0) * 30.0
            + (1.0 if proximity <= 5.0 else 0.0) * 20.0
            + self._clamp((1.10 - consolidation_ratio) / 0.35, 0.0, 1.0) * 20.0,
            0.0, 100.0,
        )

        # Tier-2 is based on leading setup evidence, not on a low fast score.
        # The first branch catches a genuine one-candle volume impulse at
        # resistance; the other branches catch gradual accumulation and range
        # expansion before the full breakout is visible.
        early_setup = (
            (
                volume_ratio >= 1.80
                and proximity <= 4.0
                and consolidation_ratio <= 1.08
            )
            or (
                volume_trend_ratio >= 1.25
                and proximity <= 8.0
                and consolidation_ratio <= 1.12
            )
            or (
                range_expansion >= 1.40
                and proximity <= 6.0
                and volume_trend_ratio >= 1.05
            )
        )
        tier = "EARLY_SPECULATIVE" if early_setup else "STANDARD"
        size_multiplier = 0.5 if tier == "EARLY_SPECULATIVE" else 1.0

        return MarketCandidate(
            symbol=symbol,
            quote_volume_24h=quote_volume,
            price_change_pct_24h=change_24h,
            fast_score=round(max(0.0, min(100.0, score)), 3),
            volume_ratio=round(volume_ratio, 4),
            momentum_3h_pct=round(momentum_3h, 4),
            range_expansion=round(range_expansion, 4),
            breakout_proximity_pct=round(proximity, 4),
            consolidation_ratio=round(consolidation_ratio, 4),
            volume_trend_ratio=round(volume_trend_ratio, 4),
            accumulation_score=round(accumulation_score, 3),
            signal_tier=tier,
            position_size_multiplier=size_multiplier,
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
            if volume >= self.min_discovery_quote_volume:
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

                # Standard-liquidity markets use the normal discovery score.
                # Below that floor, only an explicitly classified leading
                # setup is admitted. This prevents micro-liquidity noise from
                # flooding deep analysis while preserving early breakouts.
                standard_liquidity = (
                    candidate.quote_volume_24h >= self.min_quote_volume
                )
                early_setup = candidate.signal_tier == "EARLY_SPECULATIVE"
                if (
                    standard_liquidity and candidate.fast_score >= self.min_fast_score
                ) or early_setup:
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
