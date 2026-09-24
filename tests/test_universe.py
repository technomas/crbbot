import pytest
import respx
from httpx import Response
from src.exchange.mexc_client import MEXCClient
from src.scanner.universe import UniverseScanner
from src.config import settings

@pytest.mark.asyncio
async def test_universe_scanner_filters():
    mock_exchange_info = {
        "symbols": [
            {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "1", "isSpotTradingAllowed": True},
            {"symbol": "ETHUSDT", "baseAsset": "ETH", "quoteAsset": "USDT", "status": "1", "isSpotTradingAllowed": True},
            {"symbol": "SHIBUSDT", "baseAsset": "SHIB", "quoteAsset": "USDT", "status": "1", "isSpotTradingAllowed": True},
            {"symbol": "USDCUSDT", "baseAsset": "USDC", "quoteAsset": "USDT", "status": "1", "isSpotTradingAllowed": True},
            {"symbol": "SOLBTC", "baseAsset": "SOL", "quoteAsset": "BTC", "status": "1", "isSpotTradingAllowed": True},
        ]
    }
    
    mock_tickers = [
        {"symbol": "BTCUSDT", "lastPrice": "40000.0", "volume": "1000.0", "quoteVolume": "40000000.0"},
        {"symbol": "ETHUSDT", "lastPrice": "2000.0", "volume": "5000.0", "quoteVolume": "10000000.0"},
        {"symbol": "SHIBUSDT", "lastPrice": "0.00001", "volume": "1000.0", "quoteVolume": "10.0"}, # Fails volume filter
        {"symbol": "USDCUSDT", "lastPrice": "1.0", "volume": "1000.0", "quoteVolume": "1000000.0"}, # Fails stablecoin filter
        {"symbol": "SOLBTC", "lastPrice": "0.002", "volume": "100.0", "quoteVolume": "5000000.0"} # Fails USDT filter
    ]

    with respx.mock(assert_all_called=False) as respx_mock:
        respx_mock.get(f"{settings.mexc_base_url}/api/v3/exchangeInfo").mock(return_value=Response(200, json=mock_exchange_info))
        respx_mock.get(f"{settings.mexc_base_url}/api/v3/ticker/24hr").mock(return_value=Response(200, json=mock_tickers))
        
        client = MEXCClient()
        scanner = UniverseScanner(client)
        universe = await scanner.get_universe()
        await client.close()
        
        assert "BTCUSDT" in universe
        assert "ETHUSDT" in universe
        assert "SHIBUSDT" not in universe
        assert "USDCUSDT" not in universe
        assert "SOLBTC" not in universe
