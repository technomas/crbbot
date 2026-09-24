import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from typing import List
from src.models import Candle, SymbolInfo, Ticker
from src.config import settings
from src.logger import logger

# MEXC uses '60m' for 1 hour instead of '1h'
INTERVAL_MAP = {
    "5m": "5m",
    "15m": "15m",
    "1h": "60m",
    "4h": "4h",
    "1d": "1d"
}

class MEXCClient:
    def __init__(self):
        self.base_url = settings.mexc_base_url
        self.client = httpx.AsyncClient(base_url=self.base_url, timeout=15.0)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
        before_sleep=lambda retry_state: logger.warning(f"Retrying MEXC API call... Attempt {retry_state.attempt_number}")
    )
    async def _get(self, endpoint: str, params: dict = None) -> dict | list:
        response = await self.client.get(endpoint, params=params)
        response.raise_for_status()
        return response.json()

    async def get_exchange_info(self) -> List[SymbolInfo]:
        logger.info("[DATA] Fetching exchange info...")
        data = await self._get("/api/v3/exchangeInfo")
        symbols = []
        for s in data.get("symbols", []):
            symbols.append(SymbolInfo(
                symbol=s["symbol"],
                base_asset=s["baseAsset"],
                quote_asset=s["quoteAsset"],
                status=s.get("status", "0"),
                is_spot_trading_allowed=s.get("isSpotTradingAllowed", True)
            ))
        return symbols

    async def get_tickers(self) -> List[Ticker]:
        logger.info("[DATA] Fetching 24hr tickers...")
        data = await self._get("/api/v3/ticker/24hr")
        tickers = []
        for t in data:
            tickers.append(Ticker(
                symbol=t["symbol"],
                last_price=float(t["lastPrice"]),
                volume=float(t["volume"]),
                quote_volume=float(t["quoteVolume"])
            ))
        return tickers

    async def get_klines(self, symbol: str, interval: str, limit: int = 300) -> List[Candle]:
        logger.debug(f"[DATA] Fetching klines for {symbol} {interval}...")
        mexc_interval = INTERVAL_MAP.get(interval, interval)
        params = {"symbol": symbol, "interval": mexc_interval, "limit": limit}
        data = await self._get("/api/v3/klines", params=params)
        return [Candle.from_mexc_list(k) for k in data]

    async def close(self):
        await self.client.aclose()
