"""MEXC Universe selection module.
Selects active SPOT USDT pairs dynamically based on volume, liquidity, and data quality.
Includes spread protection and prevents discarding early explosion candidates.
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional
import ccxt
from src.config import config
from src.logger import logger
from src.data.cache import cache


# Excluded non-rocket assets (stablecoins, fiat pegs, commodities, and wrapped tokens)
EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "DAI", "BUSD", "USDD", "USTC", "EUR", "GBP",
    "AUD", "CAD", "CUSD", "USD", "PAXG", "XAUT", "WBTC", "WETH", "WBETH",
}
LEVERAGED_SUFFIXES = ("3L", "3S", "4L", "4S", "5L", "5S", "UP", "DOWN")


class UniverseSelector:
    """Dynamically filters MEXC SPOT markets without discriminating against new listings."""

    @staticmethod
    def get_spot_usdt_universe(
        exchange: ccxt.mexc,
        min_24h_volume: Optional[float] = None,
        max_spread_pct: Optional[float] = None,
        limit: Optional[int] = None,
        use_cache: bool = True,
    ) -> List[Dict[str, Any]]:
        """Filters active MEXC SPOT pairs quoted in USDT.

        Criteria:
        1. Spot market only (spot == True).
        2. Active status (active == True).
        3. Quote currency == USDT.
        4. Excludes stablecoins, fiat pegs, and leveraged ETF tokens (3L/3S).
        5. Meets configurable min 24h volume threshold.
        6. Spread protection: (Ask - Bid) / Last <= max_spread_pct.
        7. Sorted by 24h volume descending.
        """
        min_volume = (
            min_24h_volume
            if min_24h_volume is not None
            else config.strategy.liquidity.min_24h_quote_volume
        )
        allowed_max_spread = (
            max_spread_pct
            if max_spread_pct is not None
            else config.strategy.liquidity.max_spread_pct
        )
        max_symbols = limit or config.scanner.top_symbols_count

        cache_key = f"universe_spot_usdt_{min_volume}_{max_symbols}_{allowed_max_spread}"
        if use_cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached

        try:
            logger.info("Discovering active MEXC SPOT USDT universe...")
            exchange.load_markets()
            tickers = exchange.fetch_tickers()

            eligible: List[Dict[str, Any]] = []

            for symbol, market in exchange.markets.items():
                if not market.get("spot", False):
                    continue
                if not market.get("active", True):
                    continue
                if market.get("quote") != config.scanner.quote_currency:
                    continue

                base = str(market.get("base", "")).upper()

                # Filter out stablecoins, fiat pegs, and gold/commodity tokens
                if base in EXCLUDED_BASES or "XAUT" in base or base.startswith("GOLD") or "PAXG" in base:
                    continue

                # Filter out leveraged ETF tokens (e.g., BTC3L, ETH3S)
                if any(base.endswith(sfx) for sfx in LEVERAGED_SUFFIXES):
                    continue

                ticker = tickers.get(symbol, {})
                quote_vol = ticker.get("quoteVolume")
                last_p = ticker.get("last") or 0.0
                if quote_vol is None:
                    base_vol = ticker.get("baseVolume") or 0.0
                    quote_vol = base_vol * last_p

                quote_vol = float(quote_vol or 0.0)

                # Filter out pairs strictly below minimum safety liquidity threshold
                if quote_vol < min_volume:
                    continue

                # Spread protection
                bid = ticker.get("bid")
                ask = ticker.get("ask")
                spread_pct = 0.0
                if bid and ask and last_p > 0:
                    spread_pct = ((ask - bid) / last_p) * 100.0
                    if spread_pct > allowed_max_spread:
                        logger.debug(f"Excluding {symbol} due to wide spread: {spread_pct:.2f}% > {allowed_max_spread}%")
                        continue

                eligible.append({
                    "symbol": symbol,
                    "base": market.get("base"),
                    "quote": market.get("quote"),
                    "last_price": last_p,
                    "quote_volume": quote_vol,
                    "bid": bid,
                    "ask": ask,
                    "spread_pct": round(spread_pct, 3),
                    "high24h": ticker.get("high"),
                    "low24h": ticker.get("low"),
                    "active": market.get("active", True),
                })

            eligible.sort(key=lambda x: x["quote_volume"], reverse=True)
            result = eligible[:max_symbols]
            cache.set(cache_key, result, ttl=config.scanner.cache_ttl_seconds)
            logger.info(f"Discovered {len(result)} active SPOT pairs meeting liquidity and spread criteria.")
            return result

        except Exception as e:
            logger.error(f"Error selecting MEXC universe: {e}")
            return []
