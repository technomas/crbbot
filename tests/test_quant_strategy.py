"""Strategy, scoring, gating, Telegram, state, and universe tests."""

from __future__ import annotations

import pandas as pd
import pytest

from scanner.classifier import evaluate_setup
from scanner.config import load_config
from scanner.models import Action, Grade, MarketRegime, SetupStage
from scanner.scoring import score_signal
from scanner.state import StateStore
from scanner.strategy import timeframe_alignment
from scanner.telegram import format_signal_message, send_telegram
from scanner.universe import build_universe, is_excluded_base


def _structure(trend="UP", hh=True, hl=True, choch_up=False, bos_up=True):
    return {"trend": trend, "hh": hh, "hl": hl, "lh": not hh, "ll": False,
            "bos_up": bos_up, "bos_down": False, "choch_up": choch_up, "choch_down": False,
            "swing_high": 1.10, "swing_low": 0.90, "swing_high_idx": 100, "swing_low_idx": 80,
            "n_swing_highs": 2, "n_swing_lows": 2}


def make_feat() -> dict:
    tf = {
        "1d": {"structure": _structure(choch_up=False), "bias": "BULL", "above_ema_fast": True,
               "above_ema_slow": True, "ema_fast": 0.9, "ema_slow": 0.8, "ema_trend": 0.7,
               "close": 1.0, "rsi": 58.0, "adx": 22.0, "rvol": 1.1, "cmf": 0.05},
        "4h": {"structure": _structure(choch_up=True, bos_up=True), "bias": "BULL",
               "above_ema_fast": True, "above_ema_slow": True, "ema_fast": 0.97, "ema_slow": 0.93,
               "ema_trend": 0.85, "close": 1.0, "rsi": 60.0, "adx": 24.0, "rvol": 1.5, "cmf": 0.12,
               "range_contraction_ratio": 0.70, "atr_contraction_ratio": 0.75, "volume_dryup_ratio": 0.70,
               "absorption_score": 0.70, "sweep": {"bars_ago": 1}, "vcp_pullback_ratio": 0.60,
               "above_value_area": True, "inside_value_area": True},
        "1h": {"structure": _structure(choch_up=True, bos_up=True), "bias": "BULL",
               "above_ema_fast": True, "above_ema_slow": True, "ema_fast": 0.99, "ema_slow": 0.97,
               "ema_trend": 0.92, "close": 1.0, "rsi": 62.0, "adx": 26.0, "rvol": 2.5, "cmf": 0.20,
               "rvol_percentile": 92.0, "obv_slope": 0.10},
        "15m": {"bias": "BULL", "rvol": 1.6, "rvol_percentile": 82.0, "macd_hist": 0.002,
                "macd_hist_slope3": 0.001, "rsi": 60.0, "rsi_slope3": 1.5, "cmf": 0.15},
        "5m": {"bias": "BULL", "rvol": 1.3},
    }
    return {
        "valid": True, "source": "live", "symbol": "XYZ/USDT", "close": 1.0, "atr": 0.03, "atr_pct": 3.0,
        "last_ts_1h": 1780000000000, "asof_ms": 1780003599999,
        "has_1d": True, "has_4h": True, "has_1h": True, "has_15m": True, "has_5m": True, "tf": tf,
        "rvol": 2.5, "rvol_percentile": 92.0, "rsi14": 62.0, "rsi_slope3": 2.0, "adx": 26.0,
        "di_spread": 8.0, "macd_hist": 0.01, "macd_hist_slope3": 0.005, "macd_above": True,
        "roc3": 1.0, "roc12": 2.0, "momentum_accel": 0.20, "cmf": 0.20, "mfi": 60.0,
        "obv_slope": 0.10, "efficiency_ratio": 0.5, "bb_width_percentile": 30.0,
        "close_location": 0.80, "clv": 0.60, "body_ratio": 0.70, "upper_wick_ratio": 0.10,
        "candle_range_pct": 3.0,
        "resistance": 1.15, "support": 0.92, "next_resistance": 1.35, "prior_resistance": 0.95,
        "resistance_touches": 2, "support_touches": 2, "prior_resistance_touches": 2,
        "headroom_pct": 35.0, "distance_to_resistance_atr": 5.0, "distance_to_resistance_pct": 15.0,
        "breakout_margin_atr": 1.667, "breakout_margin_pct": 5.263,
        "swing_low": 0.90, "swing_high": 1.10, "runup_from_swing_pct": 11.1, "extension_from_swing_atr": 3.33,
        "structure_1h": _structure(choch_up=True), "structure_4h": _structure(choch_up=True),
        "structure_1d": _structure(choch_up=False),
        "range_contraction_ratio_4h": 0.70, "atr_contraction_ratio_4h": 0.75,
        "volume_dryup_ratio_4h": 0.70, "absorption_score_4h": 0.70, "effort_percentile_4h": 90.0,
        "sweep_4h": {"bars_ago": 1}, "vcp_pullback_ratio_4h": 0.60, "pullback_depths_4h": [10.0, 6.0],
        "range_contraction_ratio_1h": 0.80, "atr_contraction_ratio_1h": 0.85,
        "volume_dryup_ratio_1h": 0.80, "absorption_score_1h": 0.50,
        "rvol_4h": 1.5, "rvol_percentile_4h": 85.0, "cmf_4h": 0.12, "obv_slope_4h": 0.1,
        "above_value_area_4h": True, "inside_value_area_4h": True,
        "avwap_from_swing_low": 0.95, "avwap_sigma": 0.02, "above_avwap": True, "avwap_z": 2.5,
        "rs_btc_24": 4.0, "rs_btc_72": 5.0, "rs_btc_168": 6.0, "rs_eth_72": 4.0, "rs_eth_24": 3.0,
        "rs_valid": True, "beta_btc": 1.1,
        "bias_1d": "BULL", "bias_4h": "BULL", "bias_1h": "BULL", "bias_15m": "BULL", "bias_5m": "BULL",
        "rvol_15m": 1.6, "rvol_5m": 1.3, "macd_hist_15m": 0.002, "macd_hist_slope3_15m": 0.001,
        "rsi_15m": 60.0, "rsi_slope3_15m": 1.5, "cmf_15m": 0.15, "rvol_percentile_15m": 82.0,
        "liquidity": {"source": "orderbook", "spread_pct": 0.10, "depth_min_usd": 50000.0,
                      "est_slippage_pct": 0.05, "bid_ask_imbalance": 0.2, "full_fill": True},
        "flow": {"taker_buy_ratio": 0.62, "large_buy_ratio": 0.60},
        "quote_volume_24h_usd": 10_000_000.0,
    }


def test_breakout_with_all_evidence_is_confirmed_buy():
    cfg = load_config()
    feat = make_feat()
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    assert decision.stage == SetupStage.CONFIRMED_BREAKOUT
    assert decision.action == Action.BUY, decision.hard_gate_failures
    assert decision.grade in (Grade.A, Grade.B)
    assert decision.plan is not None
    assert decision.plan.invalidation < decision.plan.entry < decision.plan.targets["TP1"]
    assert decision.plan.rr_net_tp1 >= cfg.num("risk.min_rr_net_buy")
    assert decision.score.evidence_families >= 4


def test_missing_orderbook_blocks_live_buy_but_keeps_watchlist():
    cfg = load_config()
    feat = make_feat()
    feat["liquidity"] = None
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    assert decision.action == Action.WATCHLIST
    assert any("Order book unavailable" in f for f in decision.hard_gate_failures)


def test_unknown_regime_blocks_buy():
    cfg = load_config()
    decision = evaluate_setup(make_feat(), MarketRegime.UNKNOWN, cfg, symbol="XYZ/USDT")
    assert decision.action != Action.BUY


def test_missing_15m_blocks_confirmed_buy():
    cfg = load_config()
    feat = make_feat()
    feat["has_15m"] = False
    feat["bias_15m"] = None
    feat["tf"]["15m"] = None
    for key in ("rvol_15m", "macd_hist_15m", "macd_hist_slope3_15m", "rsi_15m", "rsi_slope3_15m", "cmf_15m", "rvol_percentile_15m"):
        feat[key] = None
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    assert decision.action == Action.WATCHLIST
    assert any("15m" in f for f in decision.hard_gate_failures)


def test_late_extension_and_pump_are_no_trade():
    cfg = load_config()
    for patch, expected in (({"runup_from_swing_pct": 50.0}, SetupStage.LATE_EXTENSION),
                            ({"rvol": 6.0, "candle_range_pct": 10.0, "runup_from_swing_pct": 30.0}, SetupStage.PUMP_RISK)):
        feat = make_feat()
        feat.update(patch)
        decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
        assert decision.stage == expected
        assert decision.action == Action.NO_TRADE
        assert decision.grade == Grade.NO_TRADE


def test_increased_volume_alone_is_not_a_buy():
    cfg = load_config()
    feat = make_feat()
    feat.update({"rvol": 8.0, "prior_resistance": None, "distance_to_resistance_atr": 6.0,
                 "distance_to_resistance_pct": 20.0, "bias_4h": "BEAR", "bias_1h": "NEUTRAL", "bias_15m": "BEAR",
                 "runup_from_swing_pct": 5.0})
    feat["tf"]["4h"]["bias"] = "BEAR"
    feat["tf"]["4h"]["structure"] = _structure(trend="DOWN", hh=False, hl=False, choch_up=False, bos_up=False)
    feat["tf"]["1h"]["bias"] = "NEUTRAL"
    feat["bias_1d"] = "BEAR"
    decision = evaluate_setup(feat, MarketRegime.BEAR, cfg, symbol="XYZ/USDT")
    assert decision.action == Action.NO_TRADE


def test_scores_are_not_probabilities_and_caps_apply():
    cfg = load_config()
    # Only structure and risk/regime are strong; correlated hype must not lift the score over the 3-family cap.
    feat = make_feat()
    for key in ("range_contraction_ratio_4h", "atr_contraction_ratio_4h", "volume_dryup_ratio_4h",
                "absorption_score_4h", "vcp_pullback_ratio_4h", "sweep_4h"):
        feat[key] = 1.0 if "ratio" in key else 0.0
    feat["rvol"] = 0.5
    feat["cmf"] = -0.2
    feat["obv_slope"] = -0.2
    feat["rs_btc_24"] = -5.0
    feat["rs_btc_72"] = -5.0
    feat["rs_btc_168"] = -5.0
    feat["rs_eth_72"] = -5.0
    score = score_signal(feat, SetupStage.CONFIRMED_BREAKOUT, None, MarketRegime.BULL, cfg)
    assert 0.0 <= score.final <= 100.0
    assert score.final <= 76.0
    assert all(0.0 <= v <= 100.0 for v in score.factors.values())


def test_timeframe_conflict_detected():
    feat = make_feat()
    feat["bias_4h"] = "BEAR"
    feat["bias_1h"] = "BULL"
    feat["bias_15m"] = "BULL"
    assert timeframe_alignment(feat)["conflict"] is True


def test_telegram_message_fields_and_watchlist_header():
    cfg = load_config()
    feat = make_feat()
    buy = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    text = format_signal_message(buy, feat, cfg)
    for token in ("XYZ/USDT", "TP1", "TP2", "TP3", "Risk/Reward", "نظام السوق", "النتيجة", "إبطال"):
        assert token in text
    assert "BUY SIGNAL" in text
    watch_feat = make_feat()
    watch_feat["liquidity"] = None
    watch = evaluate_setup(watch_feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    wtext = format_signal_message(watch, watch_feat, cfg)
    assert "WATCHLIST" in wtext and "ليست إشارة شراء" in wtext
    assert len(wtext) <= 4096


def test_telegram_requires_ok_true(monkeypatch):
    class Resp:
        status_code = 200
        headers = {}

        def json(self):
            return {"ok": False, "description": "chat not found"}

    monkeypatch.setattr("scanner.telegram.requests.post", lambda *a, **kw: Resp())
    assert send_telegram("test", "fake-token", "fake-chat", max_retries=0) is False


def test_state_dedup_and_outcomes(tmp_path):
    store = StateStore(str(tmp_path / "state.db"))
    cfg = load_config()
    feat = make_feat()
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    now = 1_800_000_000.0
    assert store.is_duplicate("XYZ/USDT", "BUY", decision.stage.value, now) is False
    sid = store.record_signal(decision, feat, sent=False, now_ts=now)
    # Un-sent (dry-run) rows never deduplicate.
    assert store.is_duplicate("XYZ/USDT", "BUY", decision.stage.value, now + 60) is False
    store.mark_sent(sid, now_ts=now)
    assert store.is_duplicate("XYZ/USDT", "BUY", decision.stage.value, now + 3600, buy_cooldown_hours=24) is True
    assert store.is_duplicate("XYZ/USDT", "BUY", decision.stage.value, now + 25 * 3600, buy_cooldown_hours=24) is False
    store.save_outcome(sid, 24, 1, 1.1, "TARGET", 10.0, 12.0, -2.0, True, False)
    assert store.has_outcome(sid, 24) is True
    store.close()


def test_pending_status_and_outcome_queue_skips_resolved(tmp_path):
    store = StateStore(str(tmp_path / "queue.db"))
    cfg = load_config()
    feat = make_feat()
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    now = 1_800_000_000.0
    old_id = store.record_signal(decision, feat, sent=True, now_ts=now)
    for horizon in (24, 72, 168):
        store.save_outcome(old_id, horizon, 1, 1.0, "HORIZON", 0.0, 0.0, 0.0, False, False)
    pending_id = store.record_signal(decision, feat, sent=False, now_ts=now + 10, initial_status="PENDING")
    row = store.conn.execute("SELECT status FROM signals WHERE id=?", (pending_id,)).fetchone()
    assert row["status"] == "PENDING"
    assert store.open_sent_signals(limit=10, horizons=[24, 72, 168]) == []
    new_id = store.record_signal(decision, feat, sent=True, now_ts=now + 20)
    open_ids = [r["id"] for r in store.open_sent_signals(limit=10, horizons=[24, 72, 168])]
    assert open_ids == [new_id]
    store.close()


def test_outcomes_use_next_open_net_costs_and_gap_fills(tmp_path):
    from scanner.exchange import OHLCV_COLS
    from scanner.outcomes import _update_one

    store = StateStore(str(tmp_path / "outcomes.db"))
    cfg = load_config()
    feat = make_feat()
    decision = evaluate_setup(feat, MarketRegime.BULL, cfg, symbol="XYZ/USDT")
    assert decision.plan is not None
    plan = decision.plan
    candle_ts = int(feat["last_ts_1h"])
    step = 3_600_000
    sid = store.record_signal(decision, feat, sent=True, now_ts=1_800_000_000.0)
    signal = dict(store.conn.execute("SELECT * FROM signals WHERE id=?", (sid,)).fetchone())

    rows = []
    for i in range(24):
        ts = candle_ts + step * (i + 1)
        if i == 0:
            op, hi, lo, cl = plan.entry, plan.entry * 1.01, plan.entry * 0.99, plan.entry
        elif i == 1:
            op = plan.invalidation * 0.90
            hi, lo, cl = op * 1.02, op * 0.98, op
        else:
            op = plan.invalidation * 0.95
            hi = lo = cl = op
        rows.append([ts, op, hi, lo, cl, 10.0, 10.0, ts + step - 1])
    frame = pd.DataFrame(rows, columns=OHLCV_COLS)

    class FakeClient:
        now_ms = candle_ts + 25 * step

        def history(self, *args, **kwargs):
            return frame

    updated = _update_one(FakeClient(), store, cfg, signal, FakeClient.now_ms)
    assert updated == 1
    out = store.conn.execute("SELECT * FROM outcomes WHERE signal_id=? AND horizon_h=24", (sid,)).fetchone()
    assert out["exit_reason"] == "STOP_GAP"
    assert out["hit_stop"] == 1
    assert out["exit_price"] == pytest.approx(plan.invalidation * 0.90)
    fee = cfg.num("risk.fee_pct") / 100.0
    slip = cfg.num("risk.slippage_pct") / 100.0
    fill = plan.entry * (1.0 + slip)
    expected = ((plan.invalidation * 0.90) * (1.0 - fee - slip) / (fill * (1.0 + fee)) - 1.0) * 100.0
    assert out["return_pct"] == pytest.approx(expected, rel=1e-9)
    store.close()


def test_universe_excludes_stable_and_leveraged_but_not_jup():
    cfg = load_config()
    assert is_excluded_base("USDC", cfg) is True
    assert is_excluded_base("BTC3L", cfg) is True
    assert is_excluded_base("JUP", cfg) is False
    tickers = {
        "AAA/USDT": {"last": 1.0, "bid": 0.999, "ask": 1.001, "quote_volume_24h": 5_000_000.0, "change_pct_24h": 2.0},
        "BBB/USDT": {"last": 1.0, "bid": 0.999, "ask": 1.001, "quote_volume_24h": 2_000_000.0, "change_pct_24h": 1.0},
        "USDC/USDT": {"last": 1.0, "bid": 0.999, "ask": 1.001, "quote_volume_24h": 9_000_000.0, "change_pct_24h": 0.0},
        "AAA3L/USDT": {"last": 1.0, "bid": 0.999, "ask": 1.001, "quote_volume_24h": 9_000_000.0, "change_pct_24h": 0.0},
    }
    pairs, rejected = build_universe(tickers, cfg)
    assert [p.symbol for p in pairs] == ["AAA/USDT", "BBB/USDT"]
    assert sum(rejected.values()) == 2
