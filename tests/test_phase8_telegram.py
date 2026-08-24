
import json
import unittest
from urllib.error import HTTPError

from telegram.client import TelegramClient, TelegramConfig
from telegram.delivery import TelegramDelivery
from telegram.formatter import format_signal
from telegram.service import SignalDeliveryService
from telegram.errors import TelegramPermanentError, TelegramTransientError


class FakeResponse:
    def __init__(self, payload):
        self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self): return json.dumps(self.payload).encode()


class FakeOpener:
    def __init__(self, payload):
        self.payload=payload
        self.calls=[]
    def __call__(self, req, timeout):
        self.calls.append((req,timeout))
        return FakeResponse(self.payload)


class FakeSleep:
    def __init__(self): self.calls=[]
    def __call__(self, seconds): self.calls.append(seconds)


class TestPhase8(unittest.TestCase):
    def sample(self):
        return {
            "symbol":"BTCUSDT",
            "score":91,
            "confidence":88,
            "grade":"A",
            "market_regime":"BULLISH",
            "reasons":["EMA alignment","Volume confirmation"],
            "trade_plan":{
                "direction":"LONG",
                "entry":100,
                "stop_loss":95,
                "tp1":110,
                "tp2":115,
                "tp3":125,
                "rr1":2,
                "rr2":3,
                "rr3":5,
            }
        }

    def test_formatter(self):
        text=format_signal(self.sample())
        self.assertIn("BTCUSDT",text)
        self.assertIn("91",text)
        self.assertIn("<code>100</code>",text)
        self.assertIn("EMA alignment",text)

    def test_client_success(self):
        opener=FakeOpener({"ok":True,"result":{"message_id":123}})
        client=TelegramClient(
            TelegramConfig("TOKEN","-100123",attempts=1),
            opener=opener,
            sleeper=lambda _:None,
        )
        result=client.send_message("hello")
        self.assertEqual(result["message_id"],123)
        self.assertEqual(len(opener.calls),1)

    def test_client_retries_transient(self):
        class Flaky:
            def __init__(self): self.n=0
            def __call__(self, req, timeout):
                self.n+=1
                if self.n<3:
                    raise OSError("network")
                return FakeResponse({"ok":True,"result":{"message_id":7}})
        flaky=Flaky()
        sleep=FakeSleep()
        client=TelegramClient(
            TelegramConfig("TOKEN","CHAT",attempts=3,base_delay=0,max_delay=0),
            opener=flaky,sleeper=sleep
        )
        self.assertEqual(client.send_message("x")["message_id"],7)
        self.assertEqual(flaky.n,3)
        self.assertEqual(len(sleep.calls),2)

    def test_client_rejects_permanent_api_error(self):
        opener=FakeOpener({"ok":False,"error_code":400,"description":"bad request"})
        client=TelegramClient(
            TelegramConfig("TOKEN","CHAT",attempts=1),
            opener=opener,sleeper=lambda _:None
        )
        with self.assertRaises(TelegramPermanentError):
            client.send_message("x")

    def test_delivery(self):
        opener=FakeOpener({"ok":True,"result":{"message_id":55}})
        client=TelegramClient(TelegramConfig("TOKEN","CHAT"),opener=opener,sleeper=lambda _:None)
        delivery=TelegramDelivery(client)
        result=delivery.send_signal(self.sample())
        self.assertTrue(result.sent)
        self.assertEqual(result.message_id,55)

    def test_service_only_approves(self):
        opener=FakeOpener({"ok":True,"result":{"message_id":55}})
        client=TelegramClient(TelegramConfig("TOKEN","CHAT"),opener=opener,sleeper=lambda _:None)
        service=SignalDeliveryService(TelegramDelivery(client))
        rejected=type("R",(),{"status":"REJECTED","signal":self.sample()})()
        result=service.deliver(rejected)
        self.assertFalse(result.sent)
        self.assertEqual(len(opener.calls),0)


if __name__=="__main__":
    unittest.main()
