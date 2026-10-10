"""
Universe Selection & Market Pair Filtering for MEXC Spot.
Enhanced with Dual 24h Change Calculation (Rolling 24h vs UTC Midnight).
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
    rolling_24h_change_pct: float     # التغير المتحرك الحقيقي خلال 24 ساعة (86400 ثانية)
    utc_daily_change_pct: float       # التغير منذ افتتاح شمعة اليوم العالمية UTC 00:00
    is_qualified: bool = True
    disqualification_reason: Optional[str] = None


class UniverseFilterConfig(BaseModel):
    min_24h_volume_usd: float = Field(default=200000.0)
    max_spread_pct: float = Field(default=0.60)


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
        asset_upper = base_asset.upper()

        if asset_upper in STABLECOIN_BLACKLIST:
            return True, f"Stablecoin / Pegged: {asset_upper}"

        if asset_upper in COMMODITY_AND_WRAPPED_BLACKLIST or asset_upper.startswith("GOLD"):
            return True, f"Commodity / Wrapped: {asset_upper}"

        for suffix in LEVERAGED_SUFFIXES:
            if asset_upper.endswith(suffix):
                return True, f"Leveraged ETF Token: {asset_upper}"

        return False, None

    def evaluate_ticker(self, ticker: Dict[str, Any]) -> FilteredPair:
        symbol = ticker.get("symbol", "")
        parts = symbol.split("/")
        base_asset = parts[0] if len(parts) > 0 else symbol
        quote_asset = parts[1] if len(parts) > 1 else ""

        # استخراج نسب التغير بدقة وتفريق الـ Rolling عن الـ UTC
        raw_pct = float(ticker.get("percentage") or 0.0)
        # إذا كانت القيمة كسرية أقل من 1 وأكبر من -1 مع وجود priceChangePercent
        if "priceChangePercent" in ticker and ticker.get("priceChangePercent") is not None:
            rolling_pct = float(ticker["priceChangePercent"]) * 100.0 if abs(float(ticker["priceChangePercent"])) < 1.0 else float(ticker["priceChangePercent"])
        else:
            rolling_pct = raw_pct

        # احتساب التغير منذ الافتتاح إذا توافر open
        open_price = float(ticker.get("open") or ticker.get("prevClosePrice") or 0.0)
        last_price = float(ticker.get("last") or ticker.get("lastPrice") or 0.0)
        if open_price > 0 and last_price > 0:
            utc_change_pct = ((last_price - open_price) / open_price) * 100.0
        else:
            utc_change_pct = rolling_pct

        if quote_asset.upper() != "USDT":
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=last_price,
                volume_24h_usd=float(ticker.get("quoteVolume") or 0.0),
                spread_pct=0.0,
                rolling_24h_change_pct=round(rolling_pct, 2),
                utc_daily_change_pct=round(utc_change_pct, 2),
                is_qualified=False,
                disqualification_reason=f"Quote asset {quote_asset} is not USDT"
            )

        is_blocked, block_reason = self.is_blacklisted(base_asset)
        if is_blocked:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=last_price,
                volume_24h_usd=float(ticker.get("quoteVolume") or 0.0),
                spread_pct=0.0,
                rolling_24h_change_pct=round(rolling_pct, 2),
                utc_daily_change_pct=round(utc_change_pct, 2),
                is_qualified=False,
                disqualification_reason=block_reason
            )

        bid = float(ticker.get("bid") or ticker.get("bidPrice") or 0.0)
        ask = float(ticker.get("ask") or ticker.get("askPrice") or 0.0)
        current_price = last_price if last_price > 0 else ((bid + ask) / 2.0 if (bid and ask) else 0.0)
        volume_24h = float(ticker.get("quoteVolume") or 0.0)

        if ask <= 0.0 or bid <= 0.0:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=999.0,
                rolling_24h_change_pct=round(rolling_pct, 2),
                utc_daily_change_pct=round(utc_change_pct, 2),
                is_qualified=False,
                disqualification_reason="Missing bid/ask order book data"
            )

        spread_pct = ((ask - bid) / ask) * 100.0

        if volume_24h < self.config.min_24h_volume_usd:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=round(spread_pct, 4),
                rolling_24h_change_pct=round(rolling_pct, 2),
                utc_daily_change_pct=round(utc_change_pct, 2),
                is_qualified=False,
                disqualification_reason=f"Volume ${volume_24h:,.0f} < ${self.config.min_24h_volume_usd:,.0f}"
            )

        if spread_pct > self.config.max_spread_pct:
            return FilteredPair(
                symbol=symbol,
                base_asset=base_asset,
                quote_asset=quote_asset,
                current_price=current_price,
                volume_24h_usd=volume_24h,
                spread_pct=round(spread_pct, 4),
                rolling_24h_change_pct=round(rolling_pct, 2),
                utc_daily_change_pct=round(utc_change_pct, 2),
                is_qualified=False,
                disqualification_reason=f"Spread {spread_pct:.2f}% > {self.config.max_spread_pct:.2f}%"
            )

        return FilteredPair(
            symbol=symbol,
            base_asset=base_asset,
            quote_asset=quote_asset,
            current_price=current_price,
            volume_24h_usd=volume_24h,
            spread_pct=round(spread_pct, 4),
            rolling_24h_change_pct=round(rolling_pct, 2),
            utc_daily_change_pct=round(utc_change_pct, 2),
            is_qualified=True,
            disqualification_reason=None
                             )
