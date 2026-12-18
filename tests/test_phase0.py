"""اختبارات المرحلة 0: قفل الإرسال، الأسرار، تصنيف الأخطاء، الرسالة."""
from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

from src.runner import resolve_send_mode
from src.scoring import ScoreBreakdown, SignalDecision, _build_targets
from src.telegram import format_signal_message, send_telegram

ROOT = Path(__file__).resolve().parents[1]
FAKE_TOKEN = "123456789:" + "A" * 35


class FakeResp:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = {"ok": True} if payload is None else payload

    def json(self):
        return self._payload


def test_gitignore_protects_dotenv():
    lines = [l.strip() for l in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert ".env" in lines
    assert "!.env.example" in lines


def test_send_requires_two_independent_locks():
    assert resolve_send_mode(False, {"allow_send": True}) is False
    assert resolve_send_mode(True, {"allow_send": False}) is False
    assert resolve_send_mode(True, {}) is False
    assert resolve_send_mode(True, {"allow_send": True}) is True
    assert resolve_send_mode(True, {"allow_send": True, "dry_run": True}) is False


def test_permanent_error_is_not_retried(monkeypatch):
    calls = []

    def post(url, **kw):
        calls.append(1)
        return FakeResp(403, {"ok": False, "error_code": 403, "description": "Forbidden"})

    monkeypatch.setattr("src.telegram.requests.post", post)
    monkeypatch.setattr("src.telegram.time.sleep", lambda s: None)
    assert send_telegram("x", FAKE_TOKEN, "1") is False
    assert len(calls) == 1


def test_rate_limit_honours_retry_after(monkeypatch):
    seq = [FakeResp(429, {"ok": False, "error_code": 429, "parameters": {"retry_after": 3}}),
           FakeResp(200, {"ok": True})]
    slept = []
    monkeypatch.setattr("src.telegram.time.sleep", lambda s: slept.append(s))
    monkeypatch.setattr("src.telegram.requests.post", lambda url, **kw: seq.pop(0))
    assert send_telegram("x", FAKE_TOKEN, "1") is True
    assert slept == [3]


def test_token_never_appears_in_logs(monkeypatch, caplog):
    payload = {"ok": False, "description": f"Bad Request: url bot{FAKE_TOKEN}/sendMessage"}
    monkeypatch.setattr("src.telegram.requests.post",
                        lambda url, **kw: FakeResp(400, payload))
    with caplog.at_level(logging.DEBUG):
        assert send_telegram("x", FAKE_TOKEN, "1") is False
    assert FAKE_TOKEN not in caplog.text


def test_long_message_is_split_within_limit(monkeypatch):
    sent = []

    def post(url, **kw):
        sent.append(kw["json"]["text"])
        return FakeResp()

    monkeypatch.setattr("src.telegram.requests.post", post)
    text = "\n".join(["سطر طويل جدًا " * 40] * 60)
    assert send_telegram(text, FAKE_TOKEN, "1") is True
    assert len(sent) >= 2
    assert all(len(s.encode("utf-16-le")) // 2 <= 4096 for s in sent)


def test_fabricated_scenario_targets_are_gone():
    feat = {"close": 1.10, "atr": 0.02, "next_resistance": 1.30}
    targets = _build_targets(feat, 0.89)
    assert not any(k.startswith("scenario_") for k in targets)
    assert targets["2R"] > targets["ATR_2x"]


def test_message_shows_stop_distance_percent():
    score = ScoreBreakdown(100, 100, 78, 85, 66, 92, 100, 0, 78.4)
    decision = SignalDecision("EARLY_SETUP", "EARLY_REVERSAL", "XYZ/USDT", score,
                              ["سبب اختبار"], 1.10, 0.89,
                              {"2R": 1.52, "ATR_2x": 1.14, "scenario_+80%": 1.98})
    feat = {"atr_pct": 1.8, "signal_candle_close_utc": "2026-12-18T09:00:00+00:00"}
    pair = SimpleNamespace(volume_24h_usd=1_234_567.0, spread_pct=0.1)
    message = format_signal_message(decision, feat, None, pair)
    assert "مسافة الوقف: 19.09%" in message
    assert "scenario_" not in message
    assert "دفتر الأوامر غير متاح" in message
    assert "ليست احتمال ربح" in message
