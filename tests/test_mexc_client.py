import pytest
import respx
from httpx import Response
from src.exchange.mexc_client import MEXCClient
from src.config import settings

@pytest.mark.asyncio
async def test_get_exchange_info():
    mock_data = {
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "baseAsset": "BTC",
                "quoteAsset": "USDT",
                "status": "1",
                "isSpotTradingAllowed": True
            }
        ]
    }
    
    with respx.mock(assert_all_called=False) as respx_mock:
        respx_mock.get(f"{settings.mexc_base_url}/api/v3/exchangeInfo").mock(
            return_value=Response(200, json=mock_data)
        )
        
        client = MEXCClient()
        symbols = await client.get_exchange_info()
        await client.close()
        
        assert len(symbols) == 1
        assert symbols[0].symbol == "BTCUSDT"
        assert symbols[0].quote_asset == "USDT"

@pytest.mark.asyncio
async def test_get_klines():
    # MEXC kline format
    mock_data = [
        [1672515782136, "16000.0", "16050.0", "15950.0", "16020.0", "100.5", 1672515842136, "1605000.0", 500, "50.0", "800000.0", "0"]
    ]
    
    with respx.mock(assert_all_called=False) as respx_mock:
        respx_mock.get(f"{settings.mexc_base_url}/api/v3/klines").mock(
            return_value=Response(200, json=mock_data)
        )
        
        client = MEXCClient()
        klines = await client.get_klines("BTCUSDT", "1h", limit=1)
        await client.close()
        
        assert len(klines) == 1
        assert klines[0].open == 16000.0
        assert klines[0].close == 16020.0
        assert klines[0].volume == 100.5
