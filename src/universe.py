"""
Universe filtering.

This module fixes the old blacklist scoping bug and provides clean,
testable pair qualification.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

STABLECOIN_BLACKLIST = {
    "USDC",
    "FDUSD",
    "TUSD",
    "DAI",
    "BUSD",
    "USDD",
    "USTC",
    "EUR",
    "USD",
    "CUSD",
    "EURT",
    "PYUSD",
}

COMMODITY_AND_WRAPPED_BLACKLIST = {
    "PAXG",
    "XAUT",
    "WBTC",
    "WETH",
    "WBNB",
}

LEVERAGED_SUFFIXES = ("3L", "3S", "4L", "4S", "5L", "5S", "UP", "DOWN")


@dataclass
class UniverseEvaluation:
    symbol: str
    base_asset: str
    quote_asset: str
    last_price: float
    volume_24h_usd: float
    spread_pct: float
    rolling_24h_change_pct: float
    is_qualified: bool
    reason: Optional[str] = None


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _rolling_change_pct(ticker: Dict[str, Any]) -> float:
    """
    Parse 24h rolling change.

    ExchangeClient normalizes the raw MEXC REST ratio into percentage points
    before this function is called. This parser does not rescale values heuristically.
    """
    if ticker.get("priceChangePercent") is not None:
        return _to_float(ticker.get("priceChangePercent"))
    return _to_float(ticker.get("percentage"))


def is_blacklisted(base_asset: str) -> Tuple[bool, Optional[str]]:
    """Check if base asset is blacklisted."""
    asset = base_asset.upper()

    if asset in STABLECOIN_BLACKLIST:
        return True, f"Stablecoin / pegged asset: {asset}"

    if asset in COMMODITY_AND_WRAPPED_BLACKLIST or asset.startswith("GOLD"):
        return True, f"Commodity / wrapped asset: {asset}"

    for suffix in LEVERAGED_SUFFIXES:
        if asset.endswith(suffix):
            return True, f"Leveraged token: {asset}"

    return False, None


def evaluate_ticker(
    ticker: Dict[str, Any],
    universe_cfg: Dict[str, Any],
) -> UniverseEvaluation:
    """Evaluate one ticker for universe qualification."""
    symbol = str(ticker.get("symbol", ""))
    parts = symbol.split("/")
    base_asset = parts[0] if len(parts) > 0 else symbol
    quote_asset = parts[1] if len(parts) > 1 else ""

    last_price = _to_float(ticker.get("last") or ticker.get("lastPrice"))
    bid = _to_float(ticker.get("bid") or ticker.get("bidPrice"))
    ask = _to_float(ticker.get("ask") or ticker.get("askPrice"))
    volume_24h_usd = _to_float(ticker.get("quoteVolume"))
    rolling_change = _rolling_change_pct(ticker)

    if not symbol or not all(map(lambda x: x == x and abs(x) != float("inf"), [last_price, bid, ask, volume_24h_usd])):
        return UniverseEvaluation(symbol, base_asset, quote_asset, last_price, volume_24h_usd, 999.0, rolling_change, False, "Invalid/non-finite ticker values")
    if volume_24h_usd < 0:
        return UniverseEvaluation(symbol, base_asset, quote_asset, last_price, volume_24h_usd, 999.0, rolling_change, False, "Negative quote volume")

    if ticker.get("active") is False:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=999.0,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason="Pair is inactive",
        )

    if quote_asset.upper() != universe_cfg.get("quote_asset", "USDT"):
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=999.0,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason=f"Quote asset {quote_asset} is not USDT",
        )

    blocked, block_reason = is_blacklisted(base_asset)
    if blocked:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=999.0,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason=block_reason,
        )

    if last_price <= 0 and bid > 0 and ask > 0:
        last_price = (bid + ask) / 2.0

    min_price = float(universe_cfg.get("min_price_usd", 0.0))
    if last_price <= min_price:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=999.0,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason="Price too low",
        )

    if bid <= 0 or ask <= 0:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=999.0,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason="Missing bid/ask",
        )

    mid = (bid + ask) / 2.0
    spread_pct = ((ask - bid) / mid) * 100.0 if mid > 0 else 999.0

    min_volume = float(universe_cfg.get("min_volume_usd", 0.0))
    max_volume = universe_cfg.get("max_volume_usd")
    max_spread = float(universe_cfg.get("max_spread_pct", 1.0))

    if volume_24h_usd < min_volume:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=spread_pct,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason=f"24h quote volume {volume_24h_usd:,.0f} USDT below minimum {min_volume:,.0f} USDT",
        )

    if max_volume is not None and volume_24h_usd > float(max_volume):
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=spread_pct,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason=f"24h quote volume {volume_24h_usd:,.0f} USDT above maximum {float(max_volume):,.0f} USDT",
        )

    if spread_pct > max_spread:
        return UniverseEvaluation(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            last_price=last_price,
            volume_24h_usd=volume_24h_usd,
            spread_pct=spread_pct,
            rolling_24h_change_pct=rolling_change,
            is_qualified=False,
            reason=f"Spread {spread_pct:.4f}% above maximum {max_spread:.4f}%",
        )

    return UniverseEvaluation(
        symbol=symbol,
        base_asset=base_asset,
        quote_asset=quote_asset,
        last_price=last_price,
        volume_24h_usd=volume_24h_usd,
        spread_pct=spread_pct,
        rolling_24h_change_pct=rolling_change,
        is_qualified=True,
        reason=None,
    )