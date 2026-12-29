"""Exchange client, rate/retry, and data-quality tests."""

from __future__ import annotations

import time

import pandas as pd
import pytest

from scanner.config import load_config
from scanner.data_quality import assess, clean_ohlcv
from scanner.exchange import MEXCClient, MEXCError, bar_close_ms, tf_ms


class FakeResponse:
    def __init__(self, status: int, payload=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _client(monkeypatch=None):
    cfg = load_config()
    return MEXCClient(cfg, sync_time=False)


def test_klines_uses_60m_and_excludes_unclosed(monkeypatch):
    client = _client()
    now = int(time.time() * 1000)
    step = tf_ms("1h")
    last_closed_open = ((now + 1) // step) * step - step
    rows = [
        [last_closed_open - step, "1", "1.1", "0.9", "1.05", "10", bar_close_ms(last_closed_open - step, "1h"), "10.5"],
        [last_closed_open, "1.05", "1.2", "1", "1.1", "11", bar_close_ms(last_closed_open, "1h"), "11.5"],
    ]
    captured = {}

    def fake_get(path, params=None, **kwargs):
        captured.update(params or {})
        return rows

    monkeypatch.setattr(client, "_request", fake_get)
    df = client.klines("ABC/USDT", "1h", 10)
    assert captured["interval"] == "60m"
    assert len(df) == 2
    assert "quote_volume" in df.columns


def test_klines_drops_invalid_rows_and_counts(monkeypatch):
    client = _client()
    now = int(time.time() * 1000)
    step = tf_ms("1h")
    open0 = ((now + 1) // step) * step - 2 * step
    rows = [
        [open0, "1", "0.8", "0.9", "1.0", "10", bar_close_ms(open0, "1h"), "10"],  # invalid high
        [open0 + step, "1", "1.1", "0.9", "1.0", "10", bar_close_ms(open0 + step, "1h"), "10"],
    ]

    def fake_get(path, params=None, **kwargs):
        return rows

    monkeypatch.setattr(client, "_request", fake_get)
    df = client.klines("ABC/USDT", "1h", 10)
    assert len(df) == 1
    assert df.attrs["dropped_rows"] == 1


def test_history_paginates_and_deduplicates(monkeypatch):
    client = _client()
    now = int(time.time() * 1000)
    step = tf_ms("1h")
    base = ((now + 1) // step) * step - 10 * step
    all_rows = []
    for i in range(10):
        o = base + i * step
        all_rows.append([o, "1", "1.1", "0.9", "1.0", "10", bar_close_ms(o, "1h"), "10"])

    def fake_get(path, params=None, **kwargs):
        start = int(params["startTime"])
        end = int(params["endTime"])
        rows = [r for r in all_rows if start <= r[0] <= end]
        return rows[:4]

    monkeypatch.setattr(client, "_request", fake_get)
    df = client.history("ABC/USDT", "1h", base, now, max_pages=10)
    assert len(df) == 10
    assert df["ts"].is_unique
    assert df["ts"].is_monotonic_increasing


def test_418_is_not_retried(monkeypatch):
    client = _client()

    class Session:
        calls = 0

        def get(self, *a, **kw):
            Session.calls += 1
            return FakeResponse(418)

    client._session = Session()
    monkeypatch.setattr("scanner.exchange.time.sleep", lambda *_: None)
    with pytest.raises(MEXCError) as exc:
        client._request("/api/v3/klines", {})
    assert exc.value.status == 418
    assert Session.calls == 1


def test_429_retries_then_succeeds(monkeypatch):
    client = _client()

    class Session:
        calls = 0

        def get(self, *a, **kw):
            Session.calls += 1
            if Session.calls == 1:
                return FakeResponse(429, {"code": 429}, {"Retry-After": "0"})
            return FakeResponse(200, [])

    client._session = Session()
    monkeypatch.setattr("scanner.exchange.time.sleep", lambda *_: None)
    assert client._request("/api/v3/klines", {}) == []
    assert Session.calls == 2


def test_tickers_derives_change_from_last_and_open(monkeypatch):
    client = _client()

    def fake_request(path, params=None, _sync=False):
        return [{"symbol": "ABCUSDT", "lastPrice": "1.02", "openPrice": "1.00", "bidPrice": "1.019",
                 "askPrice": "1.021", "quoteVolume": "5000000", "priceChangePercent": "0.02"}]

    monkeypatch.setattr(client, "_request", fake_request)
    t = client.tickers()["ABC/USDT"]
    assert abs(t["change_pct_24h"] - 2.0) < 1e-9
    assert t["quote_volume_24h"] == 5_000_000.0


def _frame(n=20, step="1h", start=0):
    ts = [start + i * tf_ms(step) for i in range(n)]
    return pd.DataFrame({
        "ts": ts, "open": [1.0] * n, "high": [1.1] * n, "low": [0.9] * n, "close": [1.0] * n,
        "volume": [10.0] * n, "quote_volume": [10.0] * n,
        "close_time": [t + tf_ms(step) - 1 for t in ts],
    })


def test_clean_ohlcv_rejects_invalid_and_duplicates():
    df = _frame(10)
    df.loc[3, "high"] = 0.5
    df.loc[4, "low"] = 2.0
    df.loc[5, "close"] = -1.0
    dup = df.iloc[[6]].copy()
    df = pd.concat([df, dup], ignore_index=True)
    cleaned, dropped = clean_ohlcv(df, "1h")
    assert len(cleaned) == 7  # 10 rows - 3 invalid - 1 duplicate
    assert dropped == 4
    assert cleaned["ts"].is_unique


def test_assess_reports_gap_stale_and_unclosed():
    cfg = load_config()
    df, _ = clean_ohlcv(_frame(300), "1h")
    now = int(df["close_time"].iloc[-1]) + 1
    q = assess(df, "1h", now, cfg)
    assert q.ok, q.reasons

    gapped = df.drop(index=10).reset_index(drop=True)
    q2 = assess(gapped, "1h", now, cfg)
    assert q2.gap_bars == 1  # one missing 1h bar is within the configured tolerance (4)
    very_gapped = df.drop(index=[10, 11, 12, 13, 14, 15]).reset_index(drop=True)
    q2b = assess(very_gapped, "1h", now, cfg)
    assert not q2b.ok and q2b.gap_bars == 6

    q3 = assess(df, "1h", now + 5 * 3_600_000, cfg)
    assert not q3.ok and any("stale" in r for r in q3.reasons)

    q4 = assess(df, "1h", int(df["ts"].iloc[-1]) + 3_600_000 - 1000, cfg)
    assert not q4.ok and any("unclosed" in r for r in q4.reasons)


def test_orderbook_metrics_exact_fill():
    from scanner.liquidity import order_book_metrics
    raw = {"bids": [["99", "10"]], "asks": [["101", "10"], ["102", "10"]]}
    m = order_book_metrics(raw, band_pct=1.0, probe_notional=500.0)
    assert m is not None
    assert m["full_fill"] is True
    assert m["buy_impact_pct"] == pytest.approx(0.0, abs=1e-9)
    assert m["spread_pct"] == pytest.approx(2.0, abs=1e-9)
    assert m["est_slippage_pct"] == pytest.approx(1.0, abs=1e-9)
    assert order_book_metrics({"bids": [["101", "1"]], "asks": [["100", "1"]]}, 1.0, 100.0) is None
