"""
Universe Selection & Market Pair Filtering for MEXC Spot.
Filters pairs by volume, spread, and blacklists non-crypto or pegged tokens.
"""

from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class FilteredPair(BaseModel):
    """Represents a validated and qualified trading pair."""
    symbol: str
    base_asset: str
    quote_asset: str
    current_price: float
    volume_24h_usd: float
    spread_pct: float
    is_qualified: bool = True
    disqualification_reason: Optional[str] = None


class UniverseFilterConfig(BaseModel):
    """Configuration thresholds for pair qualification."""
    min_24h_volume_usd: float = Field(
        default=250000.0,
        description="Minimum 24h volume to capture accumulation gems (e.g. $500k-$850k)"
    )
    max_spread_pct: float = Field(
        default=0.60,
        description="Maximum bid-ask spread percentage allowed"
    )


# القائمة السوداء للعملات المستقرة، الذهب، والرموز المشتقة
STABLECOIN_BLACKLIST = {
    "USDC", "FDUSD", "TUSD", "DAI", "BUSD", "USDD", "USTC",
    "EUR", "USD", "CUSD", "EURT", "PYUSD"
}

COMMODITY_AND_WRAPPED_BLACKLIST = {
    "PAXG", "XAUT", "WBTC", "WETH", "WBNB"
}

LEVERAGED_SUFFIXES = ("3L", "3S", "4L", "4S", "5L", "5S", "UP", "DOWN")


class UniverseManager:
    """Manages the scanning universe for MEXC SPOT."""

    def __init__(self, config: Optional[UniverseFilterConfig] = None):
        self.config = config or UniverseFilterConfig()

    def is_blacklisted(self, base_asset: str) -> tuple[bool, Optional[str]]:
        """Checks if the asset is in the blacklist or has leveraged ETF properties."""
        asset_upper = base_asset.upper()

        if asset_upper in STABLECOIN_BLACKLIST:
            return True, f"Stablecoin / Pegged Asset: {asset_upper}"

        if asset_upper in COMMODITY_AND_WRAPPED_BLACKLIST or asset_upper.startswith("GOLD"):
            return True, f"Commodity / Wrapped Token: {asset_upper}"

        for suffix in LEVERAGED_SUFFIXES:
            if asset_upper.endswith(suffix):
                return True, f"Leveraged ETF Token: {asset_upper}"

        return False, None

    def evaluate_ticker(self, ticker: Dict[str, Any]) -> FilteredPair:
        """
        Evaluates a single MEXC SPOT ticker against qualification gates.
        Expects CCXT-standardized ticker dictionary.
        """
        symbol = ticker.get("symbol", "")
        parts = symbol.split("/")
        base_asset = parts[0] if len(parts) > 0 else symbol
        quote_asset = parts[1] if len(parts) > 1 else ""

        # يجب أن يكون الزوج مقترناً بـ USDT فقط
        if quote_asset.upper() != "USDT":
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=float(ticker.get("last") or 0.0),
                volume_24h_usd=float(ticker.get("quoteVolume") or 0.0),
                spread_pct=0.0,
                is_qualified=False,
                disqualification_reason=f"Quote asset {quote_asset} is not USDT"
            )

        # فحص القائمة السوداء
        is_blocked, block_reason = self.is_blacklisted(base_asset)
        if is_blocked:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=float(ticker.get("last") or 0.0),
                volume_24h_usd=float(ticker.get("quoteVolume") or 0.0),
                spread_pct=0.0,
                is_qualified=False,
                disqualification_reason=block_reason
            )

        # حساب السبريد والأسعار
        bid = float(ticker.get("bid") or 0.0)
        ask = float(ticker.get("ask") or 0.0)
        current_price = float(ticker.get("last") or (bid + ask) / 2.0 if (bid and ask) else 0.0)
        volume_24h = float(ticker.get("quoteVolume") or 0.0)

        if ask <= 0.0 or bid <= 0.0:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=999.0,
                is_qualified=False,
                disqualification_reason="Invalid or missing order book bid/ask"
            )

        spread_pct = ((ask - bid) / ask) * 100.0

        # فحص بوابة الحجم اليومي (Threshold Gate)
        if volume_24h < self.config.min_24h_volume_usd:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=round(spread_pct, 4),
                is_qualified=False,
                disqualification_reason=f"24h Volume ${volume_24h:,.0f} below ${self.config.min_24h_volume_usd:,.0f}"
            )

        # فحص بوابة السبريد (Spread Gate)
        if spread_pct > self.config.max_spread_pct:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=round(spread_pct, 4),
                is_qualified=False,
                disqualification_reason=f"Spread {spread_pct:.2f}% exceeds {self.config.max_spread_pct:.2f}%"
            )

        # العملة اجتازت جميع البوابات بنجاح
        return FilteredPair(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            current_price=current_price,
            volume_24h_usd=volume_24h,
            spread_pct=round(spread_pct, 4),
            is_qualified=True,
            disqualification_reason=None
        )