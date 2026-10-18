"""Regression tests for issues found in the original Qwen-generated project."""
from datetime import datetime, timezone

import pandas as pd
import numpy as np

from src.classifier import SymbolState, classify_symbol
from src.features import add_indicators, rsi, relative_strength
from src.regime import MarketRegime
from src.scoring import evaluate_signal
from src.universe import evaluate_ticker


def test_normalized_percent_change_is_not_rescaled_by_universe_filter():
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
                     "min_depth_usd": 3000, "max_est_slippage_pct": 0.5,
                     "require_orderbook_for_signal": True,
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
            "drawdown_from_lookback_high_pct": 20, "relative_strength_valid": True,
            "ticker_spread_pct": 0.2}
    state, reasons = classify_symbol(feat, MarketRegime.NEUTRAL, settings)
    assert state == SymbolState.EARLY_REVERSAL
    decision = evaluate_signal("ABC/USDT", state, feat, {"spread_pct": 0.2, "bid_depth_1pct_usd": 10000,
                              "ask_depth_1pct_usd": 9000, "est_slippage_pct": 0.1},
                               MarketRegime.NEUTRAL, settings)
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


def test_early_signal_rejected_when_resistance_room_is_too_small():
    from src.classifier import SymbolState
    settings = {
        "strategy": {"min_headroom_pct": 8, "min_drawdown_from_high_pct": 12,
                     "min_depth_usd": 3000, "max_est_slippage_pct": 0.5,
                     "max_spread_pct_signal": 0.6, "min_liquidity_score_early": 25,
                     "allow_early_setup": True},
        "scoring": {"early_threshold": 40, "penalties": {}},
        "risk": {},
    }
    feat = {"valid": True, "close": 18.0, "resistance": 18.052, "support": 17.0,
            "next_resistance": 18.583, "headroom_pct": 3.24,
            "drawdown_from_lookback_high_pct": 12.5, "atr": 0.1,
            "higher_low": True, "rvol": 0.8, "relative_strength_valid": True}
    liquid = {"spread_pct": 0.0056, "bid_depth_1pct_usd": 8000,
              "ask_depth_1pct_usd": 8000, "est_slippage_pct": 0.1}
    result = evaluate_signal("QFI/USDT", SymbolState.ACCUMULATION, feat, liquid,
                             MarketRegime.NEUTRAL, settings)
    assert result.action == "NO_TRADE"
    assert "Insufficient room" in result.reasons[0]


def test_early_signal_rejected_when_either_side_book_is_too_thin():
    from src.classifier import SymbolState
    settings = {
        "strategy": {"min_headroom_pct": 8, "min_drawdown_from_high_pct": 12,
                     "min_depth_usd": 3000, "max_est_slippage_pct": 0.5,
                     "max_spread_pct_signal": 0.6, "allow_early_setup": True},
        "scoring": {"early_threshold": 40, "penalties": {}}, "risk": {},
    }
    feat = {"valid": True, "close": 1.0, "resistance": 1.1, "support": 0.9,
            "next_resistance": 1.2, "headroom_pct": 20,
            "drawdown_from_lookback_high_pct": 20, "atr": 0.02,
            "higher_low": True, "rvol": 0.8, "relative_strength_valid": True}
    liquid = {"spread_pct": 0.2, "bid_depth_1pct_usd": 816,
              "ask_depth_1pct_usd": 5000, "est_slippage_pct": 0.2}
    result = evaluate_signal("CTM/USDT", SymbolState.EARLY_REVERSAL, feat, liquid,
                             MarketRegime.NEUTRAL, settings)
    assert result.action == "NO_TRADE"
    assert "Insufficient two-sided depth" in result.reasons[0]


def test_early_signal_rejected_when_estimated_slippage_is_too_high():
    from src.classifier import SymbolState
    settings = {
        "strategy": {"min_headroom_pct": 8, "min_drawdown_from_high_pct": 12,
                     "min_depth_usd": 3000, "max_est_slippage_pct": 0.5,
                     "max_spread_pct_signal": 0.6, "allow_early_setup": True},
        "scoring": {"early_threshold": 40, "penalties": {}}, "risk": {},
    }
    feat = {"valid": True, "close": 1.0, "resistance": 1.1, "support": 0.9,
            "next_resistance": 1.2, "headroom_pct": 20,
            "drawdown_from_lookback_high_pct": 20, "atr": 0.02,
            "higher_low": True, "rvol": 0.8, "relative_strength_valid": True}
    liquid = {"spread_pct": 0.2, "bid_depth_1pct_usd": 5000,
              "ask_depth_1pct_usd": 5000, "est_slippage_pct": 0.7}
    result = evaluate_signal("XYZ/USDT", SymbolState.EARLY_REVERSAL, feat, liquid,
                             MarketRegime.NEUTRAL, settings)
    assert result.action == "NO_TRADE"
    assert "slippage" in result.reasons[0]


def test_signal_rejected_without_orderbook_when_required():
    from src.classifier import SymbolState
    settings = {"strategy": {"require_orderbook_for_signal": True}, "scoring": {}, "risk": {}}
    feat = {"valid": True, "close": 1.0, "resistance": 1.1, "support": 0.9,
            "next_resistance": 1.2, "headroom_pct": 20, "drawdown_from_lookback_high_pct": 20,
            "atr": 0.02, "higher_low": True, "rvol": 0.8, "relative_strength_valid": True}
    result = evaluate_signal("XYZ/USDT", SymbolState.EARLY_REVERSAL, feat, None,
                             MarketRegime.NEUTRAL, settings)
    assert result.action == "NO_TRADE"
    assert "Order-book data unavailable" in result.reasons[0]


def test_nearest_overhead_resistance_uses_real_historical_level_not_synthetic_markup():
    from src.features import get_recent_levels
    highs = [10.0, 12.0, 11.0, 13.0, 11.5, 14.0, 12.5]
    rows = []
    for idx, high in enumerate(highs):
        rows.append({"timestamp": pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=idx),
                     "open": high * 0.98, "high": high, "low": high * 0.95,
                     "close": high * 0.99, "volume": 1000.0})
    # Signal candle is excluded from level discovery; the observed current close is 11.7.
    rows.append({"timestamp": pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(hours=7),
                 "open": 11.6, "high": 100.0, "low": 11.4, "close": 11.7, "volume": 1000.0})
    df = pd.DataFrame(rows)
    resistance, support, overhead = get_recent_levels(df, lookback=7, support_lookback=5,
                                                       exclude_last=1, fractal_k=1)
    assert resistance == 14.0
    assert support > 0
    assert overhead == 12.0  # nearer true swing high, not resistance + an arbitrary percentage


def test_zero_minimum_price_does_not_reject_valid_micro_price_pair():
    ticker = {"symbol": "MICRO/USDT", "last": 0.0000004, "bid": 0.000000399,
              "ask": 0.000000401, "quoteVolume": 600000.0, "active": True}
    result = evaluate_ticker(ticker, {"quote_asset": "USDT", "min_volume_usd": 500000,
                                      "max_volume_usd": None, "max_spread_pct": 0.6,
                                      "min_price_usd": 0.0})
    assert result.is_qualified is True


def test_current_ticker_drift_stops_stale_closed_candle_signal():
    from src.classifier import SymbolState
    settings = {"strategy": {"max_drift_from_closed_candle_pct": 3.0,
                              "max_spread_pct_signal": 0.6,
                              "min_depth_usd": 3000,
                              "max_est_slippage_pct": 0.5,
                              "min_headroom_pct": 8,
                              "min_drawdown_from_high_pct": 12},
                "scoring": {}, "risk": {}}
    feat = {"valid": True, "close": 1.0, "ticker_last_price": 1.05,
            "resistance": 1.2, "support": 0.8, "next_resistance": 1.2,
            "headroom_pct": 20, "drawdown_from_lookback_high_pct": 20,
            "atr": 0.02, "rvol": 0.8, "higher_low": True,
            "relative_strength_valid": True}
    liquid = {"spread_pct": 0.1, "bid_depth_1pct_usd": 5000,
              "ask_depth_1pct_usd": 5000, "est_slippage_pct": 0.1}
    result = evaluate_signal("XYZ/USDT", SymbolState.EARLY_REVERSAL, feat, liquid,
                             MarketRegime.NEUTRAL, settings)
    assert result.action == "NO_TRADE"
    assert "stale entry reference" in result.reasons[0]


def test_relative_strength_is_invalid_if_timestamp_gap_means_not_72_hours():
    from src.features import relative_strength
    times_coin = list(pd.date_range("2026-01-01", periods=80, freq="h", tz="UTC"))
    # Remove observations near both the lookback start and mid-series. Even if 72 rows
    # remain, the closest timestamp at/before T-72h is now too old to represent 72 hours.
    times_coin = [t for i, t in enumerate(times_coin) if i not in {5, 6, 7, 8, 20, 21, 22, 23, 24, 25, 26, 27}]
    times_btc = times_coin.copy()
    coin = pd.DataFrame({"timestamp": times_coin, "close": [100.0 + i for i in range(len(times_coin))]})
    btc = pd.DataFrame({"timestamp": times_btc, "close": [100.0] * len(times_btc)})
    assert relative_strength(coin, btc, periods=72) == 0.0


def test_full_feature_pipeline_classifies_synthetic_decline_to_reversal():
    import json
    import numpy as np
    from pathlib import Path
    from src.classifier import classify_symbol
    from src.features import build_feature_snapshot, add_indicators

    start = pd.Timestamp("2026-10-09T16:00:00Z")
    coin_rows = []
    btc_rows = []
    for i in range(220):
        if i < 80:
            close = 100.0 - 0.55 * i
        elif i < 160:
            close = 56.0 - 0.17 * (i - 80)
        elif i < 195:
            close = 42.0 + 0.025 * (i - 160) + 0.3 * np.sin(i)
        else:
            close = 44.0 + 0.13 * (i - 195) + 0.45 * np.sin((i - 195) * 1.4)
        open_ = close * (1.0 - 0.002 * np.sin(i * 0.5))
        high = max(open_, close) * 1.006
        low = min(open_, close) * 0.994
        ts = start + pd.Timedelta(hours=i)
        volume = 1000.0 if i < 175 else 750.0
        coin_rows.append({"timestamp": ts, "open": open_, "high": high, "low": low,
                          "close": close, "volume": volume})
        btc_close = 100.0 + 0.003 * i
        btc_rows.append({"timestamp": ts, "open": btc_close * 0.999,
                         "high": btc_close * 1.003, "low": btc_close * 0.997,
                         "close": btc_close, "volume": 5000.0})

    context_rows = []
    for i in range(180):
        close = 100.0 - i * 0.35 if i < 140 else 51.0 + 0.04 * (i - 140)
        context_rows.append({"timestamp": pd.Timestamp("2026-09-18T00:00:00Z") + pd.Timedelta(hours=4 * i),
                             "open": close * 0.999, "high": close * 1.01,
                             "low": close * 0.99, "close": close, "volume": 10000.0})

    one_h = add_indicators(pd.DataFrame(coin_rows))
    four_h = add_indicators(pd.DataFrame(context_rows))
    btc_one_h = add_indicators(pd.DataFrame(btc_rows))
    settings = json.loads(Path("config/settings.json").read_text(encoding="utf-8"))
    feat = build_feature_snapshot(one_h, four_h, btc_one_h, settings)
    state, reasons = classify_symbol(feat, MarketRegime.BEAR, settings)

    assert feat["valid"] is True
    assert feat["range_history_bars"] == 168
    assert feat["drawdown_from_lookback_high_pct"] >= settings["strategy"]["min_drawdown_from_high_pct"]
    assert feat["relative_strength_valid"] is True
    assert state == SymbolState.EARLY_REVERSAL
    assert any("higher-low" in reason.lower() for reason in reasons)


def test_btc_regime_does_not_call_a_stale_24h_return_strong_bear():
    from src.regime import classify_btc_regime
    times = list(pd.date_range("2026-09-01T00:00:00Z", periods=60, freq="4h"))
    closes = np.linspace(100, 70, len(times))
    df = pd.DataFrame({"timestamp": times, "close": closes})
    # Remove the rows around T-24h so the closest prior point is 32h old.
    df = df.drop(index=[52, 53]).reset_index(drop=True)
    assert classify_btc_regime(df) == MarketRegime.BEAR


def test_rsi_matches_classic_wilder_reference_example():
    # Canonical Wilder RSI example (14-period): final RSI is approximately 70.46.
    closes = pd.Series([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10,
                        45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28])
    value = rsi(closes, 14).iloc[-1]
    assert abs(value - 70.46) < 0.02


def test_strong_bear_gate_also_applies_to_breakout_without_valid_relative_strength():
    from src.classifier import SymbolState
    settings = {"strategy": {"max_spread_pct_signal": 0.6,
                              "min_depth_usd": 3000,
                              "max_est_slippage_pct": 0.5,
                              "min_headroom_pct": 8,
                              "strong_bear_requires_relative_strength": 3},
                "scoring": {}, "risk": {}}
    feat = {"valid": True, "close": 1.1, "resistance": 1.0, "support": 0.9,
            "next_resistance": 1.3, "headroom_pct": 18, "atr": 0.02,
            "rvol": 2.0, "relative_strength_valid": False,
            "relative_strength_72h": 0.0, "ticker_spread_pct": 0.1}
    book = {"spread_pct": 0.1, "bid_depth_1pct_usd": 20000,
            "ask_depth_1pct_usd": 20000, "est_slippage_pct": 0.1}
    result = evaluate_signal("XYZ/USDT", SymbolState.BREAKOUT, feat, book,
                             MarketRegime.STRONG_BEAR, settings)
    assert result.action == "NO_TRADE"
    assert "lacks verified relative strength" in result.reasons[0]


def test_closed_candle_age_uses_close_time_not_open_time():
    from datetime import datetime, timezone
    from src.runner import _closed_candle_age_hours
    frame = pd.DataFrame({"timestamp": [pd.Timestamp("2026-10-18T10:00:00Z")]})
    now = datetime(2026, 10, 18, 11, 30, tzinfo=timezone.utc)
    assert abs(_closed_candle_age_hours(frame, 1, now) - 0.5) < 1e-9
