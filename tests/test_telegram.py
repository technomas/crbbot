import pytest
import respx
from httpx import Response
from src.services.telegram import TelegramService
from src.models import SignalResult, SignalLevel, TradeSetup

@pytest.mark.asyncio
async def test_send_signal_success():
    signal = SignalResult(
        symbol="BTCUSDT",
        level=SignalLevel.CONFIRMED_SETUP,
        score=85.0,
        setup_type="Early Bullish Transition",
        trade_setup=TradeSetup(
            entry_zone_low=40000.0,
            entry_zone_high=40500.0,
            stop_loss=38500.0,
            tp1=42000.0,
            tp2=44000.0,
            tp3=46000.0,
            risk_reward_ratio=2.1,
            atr=500.0
        ),
        reasons=["Liquidity sweep + reclaim", "Volume expansion"],
        risks=["Near resistance at 42000"]
    )
    
    with respx.mock(assert_all_called=False) as respx_mock:
        # Mock Telegram API
        respx_mock.post("https://api.telegram.org/botTEST_TOKEN/sendMessage").mock(
            return_value=Response(200, json={"ok": True, "result": {}})
        )
        
        service = TelegramService()
        service.bot_token = "TEST_TOKEN"
        service.chat_id = "123456"
        
        success = await service.send_signal(signal)
        await service.close()
        
        assert success is True
