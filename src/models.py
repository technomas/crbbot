from pydantic import BaseModel
from datetime import datetime
from typing import List

class Candle(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades_count: int = 0

    @classmethod
    def from_mexc_list(cls, data: list) -> "Candle":
        # MEXC/Binance Kline format: 
        # [0:Open time, 1:Open, 2:High, 3:Low, 4:Close, 5:Volume, 6:Close time, 7:Quote asset volume, 8:Number of trades...]
        return cls(
            timestamp=datetime.fromtimestamp(data[0] / 1000),
            open=float(data[1]),
            high=float(data[2]),
            low=float(data[3]),
            close=float(data[4]),
            volume=float(data[5]),
            quote_volume=float(data[7]),
            trades_count=int(data[8]) if len(data) > 8 else 0
        )

class SymbolInfo(BaseModel):
    symbol: str
    base_asset: str
    quote_asset: str
    status: str
    is_spot_trading_allowed: bool

class Ticker(BaseModel):
    symbol: str
    last_price: float
    volume: float
    quote_volume: float
