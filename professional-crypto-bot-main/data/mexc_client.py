"""Compatibility facade for the canonical public MEXC adapter."""
from exchange.mexc import MEXCPublicClient, ExchangeError

MEXCClientError = ExchangeError


class MEXCClient(MEXCPublicClient):
    def get_klines(self, symbol, timeframe, limit=500, **kwargs):
        return self.klines(symbol, timeframe, limit=limit, **kwargs)

    def get_ticker_24h(self, symbol, use_cache=True):
        return self.ticker_24h(symbol)

    def get_all_symbols(self):
        return self.symbols()

    def close(self):
        return None