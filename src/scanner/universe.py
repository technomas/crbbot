from typing import List
from src.exchange.mexc_client import MEXCClient
from src.models import SymbolInfo, Ticker
from src.config import settings
from src.logger import logger

class UniverseScanner:
    def __init__(self, client: MEXCClient):
        self.client = client

    async def get_universe(self) -> List[str]:
        logger.info("[SCAN] Starting universe scan...")
        symbols_info = await self.client.get_exchange_info()
        tickers = await self.client.get_tickers()

        ticker_map = {t.symbol: t for t in tickers}
        eligible_symbols = []

        for info in symbols_info:
            if info.quote_asset != "USDT":
                continue
            
            if info.status != "1" or not info.is_spot_trading_allowed:
                continue

            ticker = ticker_map.get(info.symbol)
            if not ticker:
                continue

            if ticker.quote_volume < settings.min_24h_quote_volume:
                continue
            
            # Exclude stablecoins
            if info.base_asset in ["USDC", "TUSD", "BUSD", "DAI", "FDUSD", "USDD"]:
                continue

            eligible_symbols.append({
                "symbol": info.symbol,
                "quote_volume": ticker.quote_volume
            })

        eligible_symbols.sort(key=lambda x: x["quote_volume"], reverse=True)
        top_symbols = [s["symbol"] for s in eligible_symbols[:settings.top_symbols_count]]
        
        logger.info(f"[SCAN] Found {len(eligible_symbols)} eligible symbols. Selected top {len(top_symbols)}.")
        return top_symbols
