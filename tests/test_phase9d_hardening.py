
import os
import tempfile
import unittest

from runtime.signals import PersistentSignalRegistry, SignalIdentity
from exchange.mexc import MEXCPublicClient, ExchangeError


class TestPhase9DHardening(unittest.TestCase):
    def identity(self):
        return SignalIdentity("BTCUSDT", "LONG", 100, 95, 110, 123)

    def test_failed_delivery_remains_retryable(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            first = PersistentSignalRegistry(path, 1000, 100)
            self.assertTrue(first.accept(self.identity()))

            second = PersistentSignalRegistry(path, 1000, 100)
            self.assertTrue(second.is_duplicate(self.identity()))
            self.assertTrue(second.accept(self.identity()))

    def test_sent_signal_becomes_duplicate_after_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            first = PersistentSignalRegistry(path, 1000, 100)
            self.assertTrue(first.accept(self.identity()))
            first.mark_sent(self.identity())

            second = PersistentSignalRegistry(path, 1000, 100)
            self.assertTrue(second.is_duplicate(self.identity()))
            self.assertFalse(second.accept(self.identity()))

    def test_state_contains_pending_and_seen(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            registry = PersistentSignalRegistry(path, 1000, 100)
            registry.accept(self.identity())
            text = open(path, encoding="utf-8").read()
            self.assertIn('"pending"', text)
            self.assertIn('"seen"', text)

    def test_mexc_retry_on_transient_error(self):
        class FakeClient(MEXCPublicClient):
            def __init__(self):
                super().__init__(attempts=3, base_delay=0, max_delay=0)
                self.calls = 0

            def _get_json_once(self, path, params):
                self.calls += 1
                if self.calls < 3:
                    raise ExchangeError("temporary")
                return {"ok": True}

        client = FakeClient()
        self.assertEqual(client._get_json("/x", {}), {"ok": True})
        self.assertEqual(client.calls, 3)


if __name__ == "__main__":
    unittest.main()
