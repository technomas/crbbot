"""Regression tests for execution-cost math and live-delivery safety."""

import copy

import pandas as pd
import pytest

from scanner.backtest import _simulate
from scanner.config import Config, ConfigError, load_config
from scanner.data_quality import assess
from scanner.exchange import tf_ms


def _bars(rows):
    base = 1_800_000_000_000
    step = tf_ms("1h")
    return pd.DataFrame([
        {"ts": base + i * step, "open": o, "high": h, "low": l, "close": c}
        for i, (o, h, l, c) in enumerate(rows)
    ])


def test_backtest_uses_multiplicative_fees_and_slippage():
    cfg = load_config()
    # Signal candle, then an ordinary entry candle, then target candle.
    bars = _bars([(100, 101, 99, 100), (100, 102, 99, 101), (102, 106, 101, 105)])
    result = _simulate(bars, 0, 95, 104, cfg, 2)
    assert result is not None
    entry_cost = result["entry"] * (1 + cfg.num("risk.fee_pct") / 100)
    exit_net = 104 * (1 - cfg.num("risk.slippage_pct") / 100) * (1 - cfg.num("risk.fee_pct") / 100)
    expected = (exit_net / entry_cost - 1) * 100
    assert result["exit_reason"] == "TARGET"
    assert result["net_return_pct"] == pytest.approx(expected)
    assert result["r_multiple"] > 0


def test_backtest_skips_entry_gap_beyond_target():
    cfg = load_config()
    bars = _bars([(100, 101, 99, 100), (110, 112, 109, 111), (111, 112, 110, 111)])
    assert _simulate(bars, 0, 95, 105, cfg, 2) is None


def test_backtest_skips_entry_gap_below_stop():
    cfg = load_config()
    bars = _bars([(100, 101, 99, 100), (90, 92, 89, 91), (91, 92, 90, 91)])
    assert _simulate(bars, 0, 95, 105, cfg, 2) is None


def test_config_rejects_string_boolean_for_live_delivery():
    raw = copy.deepcopy(load_config().raw)
    raw["runtime"]["allow_send"] = "false"
    with pytest.raises(ConfigError, match="JSON boolean"):
        Config(raw)


def test_default_config_keeps_live_delivery_disabled():
    cfg = load_config()
    assert cfg.boolean("runtime.allow_send") is False
    assert cfg.boolean("runtime.send_watchlist") is False


def test_quality_rejects_excessive_dropped_rows():
    cfg = load_config()
    step = tf_ms("1h")
    now = 1_800_000_000_000
    n = cfg.integer("quality.min_bars.1h")
    start = now - (n + 1) * step
    ts = [start + i * step for i in range(n)]
    df = pd.DataFrame({
        "ts": ts,
        "open": [1.0] * n,
        "high": [1.1] * n,
        "low": [0.9] * n,
        "close": [1.0] * n,
        "volume": [10.0] * n,
        "quote_volume": [10.0] * n,
        "close_time": [t + step - 1 for t in ts],
    })
    df.attrs["dropped_rows"] = 20
    result = assess(df, "1h", now, cfg)
    assert not result.ok
    assert any("dropped-row ratio" in reason for reason in result.reasons)


def test_trade_plan_net_rr_uses_multiplicative_execution_costs():
    from scanner.risk import build_trade_plan

    cfg = load_config()
    feat = {"close": 100.0, "atr": 2.0, "support": 98.0}
    plan = build_trade_plan(feat, cfg)
    assert plan is not None
    fee = cfg.num("risk.fee_pct") / 100
    slip = cfg.num("risk.slippage_pct") / 100
    entry_cost = 100.0 * (1 + slip) * (1 + fee)
    stop_net = plan.invalidation * (1 - slip) * (1 - fee)
    target_net = plan.targets["TP1"] * (1 - slip) * (1 - fee)
    expected_rr = (target_net - entry_cost) / (entry_cost - stop_net)
    assert plan.rr_net_tp1 == pytest.approx(expected_rr)


def test_backtest_later_gap_through_stop_fills_at_open():
    cfg = load_config()
    bars = _bars([(100, 101, 99, 100), (100, 102, 99, 101), (93, 96, 92, 94)])
    result = _simulate(bars, 0, 95, 110, cfg, 2)
    assert result is not None
    assert result["exit_reason"] == "GAP_STOP"
    assert result["exit_price"] == pytest.approx(93)


def test_backtest_later_gap_through_target_fills_at_open():
    cfg = load_config()
    bars = _bars([(100, 101, 99, 100), (100, 102, 99, 101), (112, 114, 111, 113)])
    result = _simulate(bars, 0, 95, 110, cfg, 2)
    assert result is not None
    assert result["exit_reason"] == "GAP_TARGET"
    assert result["exit_price"] == pytest.approx(112)


def test_backtest_same_bar_stop_and_target_uses_conservative_stop():
    cfg = load_config()
    bars = _bars([(100, 101, 99, 100), (100, 102, 99, 101), (100, 112, 94, 105)])
    result = _simulate(bars, 0, 95, 110, cfg, 2)
    assert result is not None
    assert result["exit_reason"] == "STOP"
    assert result["exit_price"] == pytest.approx(95)
