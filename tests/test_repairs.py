"""Regression tests for issues found in the original Qwen-generated project."""
from datetime import datetime, timezone

import pandas as pd

from src.classifier import SymbolState, classify_symbol
from src.features import add_indicators, rsi, relative_strength
from src.regime import MarketRegime
from src.scoring import evaluate_signal
from src.universe import evaluate_ticker


def test_small_mexc_percent_change_is_not_multiplied_by_100():
    ticker = {"symbol": "ABC/USDT", "last": 1, "bid": 0.999, "ask": 1.001,
              "quoteVolume": 1_000_000, "priceChangePercent": 0.5, "active": True}
    result = evaluate_ticker(ticker, {"quote_asset": "USDT", "min_volume_usd": 1,
                                      "max_volume_usd": None, "max_spread_pct": 1,
                                      "min_price_usd": 0})
    assert result.is_qualified
    assert result.rolling_24h_change_pct == 0.5


def test_rsi_monotonic_rise_is_not_neutral_50():
    values = pd.Series(range(1, 40), dtype=float)
    out = rsi(values, 14)
    assert out.iloc[-1] == 100.0


def test_relative_strength_aligns_matching_timestamps():
    t0 = pd.date_range("2026-01-01", periods=80, freq="h", tz="UTC")
    coin = pd.DataFrame({"timestamp": t0, "close": [100 + i for i in range(80)]})
    btc = pd.DataFrame({"timestamp": t0.delete(10), "close": [100.0] * 79})
    # Coin and BTC series are compared only at common timestamps; no crash or index mismatch.
    assert relative_strength(coin, btc, periods=60) > 0


def test_accumulation_path_can_become_early_setup():
    settings = {
        "strategy": {"allow_early_setup": True, "max_runup_from_support_pct": 35,
                     "max_distance_from_breakout_atr": 2.5, "max_spread_pct_signal": 0.6,
                     "min_headroom_pct": 8, "min_liquidity_score_early": 25,
                     "strong_bear_requires_relative_strength": 3},
        "scoring": {"confirmed_threshold": 65, "early_threshold": 48,
                    "penalties": {"strong_bear_market": 8, "late_entry": 8, "low_depth": 5}},
        "risk": {"invalidation_atr_multiplier": 0.5},
    }
    feat = {"valid": True, "close": 1.0, "resistance": 1.1, "support": 0.9,
            "next_resistance": 1.2, "atr": 0.02, "rvol": 0.8, "higher_low": True,
            "higher_high": False, "range_contraction": True, "atr_contraction": True,
            "volume_dry_up": True, "close_above_ema20": True, "close_above_ema50": False,
            "uptrend_4h": False, "downtrend_4h": True, "runup_from_support_pct": 11,
            "distance_from_breakout_atr": 0, "headroom_pct": 20, "relative_strength_72h": 2,
            "ticker_spread_pct": 0.2}
    state, reasons = classify_symbol(feat, MarketRegime.NEUTRAL, settings)
    assert state == SymbolState.EARLY_REVERSAL
    decision = evaluate_signal("ABC/USDT", state, feat, None, MarketRegime.NEUTRAL, settings)
    assert decision.action == "EARLY_SETUP"
    assert decision.score is not None and 0 <= decision.score.final <= 100


def test_closed_candle_indicators_reject_invalid_ohlc_rows():
    ts = pd.date_range("2026-01-01", periods=90, freq="h", tz="UTC")
    df = pd.DataFrame({"timestamp": ts, "open": [1.0]*90, "high": [1.1]*90,
                       "low": [0.9]*90, "close": [1.0]*90, "volume": [100.0]*90})
    df.loc[5, "high"] = 0.8  # invalid: high below open and close
    cleaned = add_indicators(df)
    assert len(cleaned) == 89
    assert (cleaned["high"] >= cleaned[["open", "low", "close"]].max(axis=1)).all()


def test_mexc_ticker_percent_ratio_is_normalized_by_exchange_client(monkeypatch):
    from src.exchange import ExchangeClient
    client = ExchangeClient({"exchange": {"request_timeout_ms": 1000, "max_retries": 0}})
    monkeypatch.setattr(client, "_get", lambda path, params=None: [{
        "symbol": "ABCUSDT", "lastPrice": "1", "bidPrice": "0.999",
        "askPrice": "1.001", "quoteVolume": "800000", "priceChangePercent": "0.004"
    }])
    ticker = client.fetch_tickers()["ABC/USDT"]
    assert abs(ticker["priceChangePercent"] - 0.4) < 1e-9


def test_mexc_rest_uses_60m_interval_for_hourly_candles(monkeypatch):
    from src.exchange import ExchangeClient
    client = ExchangeClient({"exchange": {"request_timeout_ms": 1000, "max_retries": 0}})
    captured = {}
    now_ms = int(pd.Timestamp.now(tz="UTC").timestamp() * 1000)
    # Two completed candles with explicit close timestamps.
    rows = [[now_ms-7_200_000, "1", "1.1", "0.9", "1.05", "10", now_ms-3_600_001, "10"],
            [now_ms-3_600_000, "1.05", "1.2", "1", "1.1", "11", now_ms-1, "11"]]
    def fake_get(path, params=None):
        captured.update(params or {})
        return rows
    monkeypatch.setattr(client, "_get", fake_get)
    df = client.fetch_closed_ohlcv("ABC/USDT", "1h", 10)
    assert captured["interval"] == "60m"
    assert len(df) == 2


def test_telegram_http_200_with_ok_false_is_failure(monkeypatch):
    from src.telegram import send_telegram
    class Response:
        status_code = 200
        def json(self): return {"ok": False, "description": "chat not found"}
    monkeypatch.setattr("src.telegram.requests.post", lambda *a, **kw: Response())
    assert send_telegram("test", "fake-token", "fake-chat") is False
