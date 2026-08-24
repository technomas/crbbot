import os, unittest
from unittest.mock import patch
import main

class TestPhase9BRuntime(unittest.TestCase):
    def test_modes(self):
        for mode in ("test","production","telegram-test"):
            self.assertEqual(main._load_mode(mode),mode)
        with self.assertRaises(main.ConfigurationError): main._load_mode("invalid")

    def test_context(self):
        ctx=main.build_context()
        self.assertIsNotNone(ctx.config)
        self.assertIsNotNone(ctx.health)
        self.assertIsNone(ctx.pipeline)

    def test_test_mode(self):
        self.assertEqual(main.main(["--mode","test"]),0)

if __name__=="__main__": unittest.main()
