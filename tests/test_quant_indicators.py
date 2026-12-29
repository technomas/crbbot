"""Golden-value and invariant tests for the new indicator library."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scanner import indicators as ind

WILDER = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
          45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
          46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18, 44.22, 44.57,
          43.42, 42.66, 43.13]


def test_rsi_wilder_golden():
    r = ind.rsi(WILDER, 14)
    assert r[14] == pytest.approx(70.4642, abs=1e-3)
    assert r[15] == pytest.approx(66.2496, abs=1e-2)
    assert r[16] == pytest.approx(66.4809, abs=1e-2)


def test_rsi_warmup_is_nan_not_filled():
    r = ind.rsi(WILDER, 14)
    assert np.isnan(r[:14]).all()


def test_rsi_monotonic_edges():
    up = np.arange(1.0, 60.0)
    assert ind.rsi(up, 14)[-1] == pytest.approx(100.0)
    assert ind.rsi(up[::-1].copy(), 14)[-1] == pytest.approx(0.0)
    assert ind.rsi(np.full(60, 10.0), 14)[-1] == pytest.approx(50.0)


def test_ema_is_sma_seeded():
    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    out = ind.ema(x, 3)
    assert np.isnan(out[:2]).all()
    assert out[2] == pytest.approx(2.0)
    alpha = 2.0 / 4.0
    assert out[3] == pytest.approx(2.0 + alpha * (4.0 - 2.0))


def test_atr_wilder_constant_range():
    n = 120
    c = np.full(n, 100.0)
    a = ind.atr(c + 1.0, c - 1.0, c, 14)
    assert np.isnan(a[:13]).all()
    assert a[-1] == pytest.approx(2.0, abs=1e-9)


def test_atr_is_not_simple_mean_of_true_range():
    rng = np.random.default_rng(7)
    c = 100 + np.cumsum(rng.normal(0, 1.5, 200))
    h, l = c + rng.uniform(0.2, 2.0, 200), c - rng.uniform(0.2, 2.0, 200)
    tr = ind.true_range(h, l, c)
    sma_atr = pd.Series(tr).rolling(14).mean().to_numpy()[-1]
    assert abs(ind.atr(h, l, c, 14)[-1] - sma_atr) > 1e-6


def test_adx_bounds_and_warmup():
    rng = np.random.default_rng(3)
    c = 100 + np.cumsum(rng.normal(0.3, 1.0, 300))
    h, l = c + 1.0, c - 1.0
    d = ind.adx(h, l, c, 14)
    v = d["adx"][np.isfinite(d["adx"])]
    assert v.size > 100
    assert (v >= 0).all() and (v <= 100).all()
    assert np.isnan(d["adx"][:27]).all()


def test_bollinger_uses_population_std():
    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    bb = ind.bollinger(x, 5, 2.0)
    assert bb["mid"][-1] == pytest.approx(3.0)
    assert bb["upper"][-1] == pytest.approx(3.0 + 2.0 * np.std(x, ddof=0))


def test_macd_consistent_with_emas():
    rng = np.random.default_rng(4)
    c = 100 + np.cumsum(rng.normal(0, 1.0, 200))
    m = ind.macd(c, 12, 26, 9)
    assert np.isnan(m["hist"][:25]).all()
    assert m["hist"][-1] == pytest.approx(m["line"][-1] - m["signal"][-1])


def test_volume_profile_conserves_volume_and_contains_poc():
    rng = np.random.default_rng(2)
    n = 200
    c = 100 + np.cumsum(rng.normal(0, 0.4, n))
    h, l = c + 0.6, c - 0.6
    qv = rng.uniform(1000, 5000, n)
    p = ind.volume_profile(h, l, qv, bins=40, value_area=0.70)
    assert p is not None
    assert p["val"] <= p["poc"] <= p["vah"]
    assert p["hist"].sum() == pytest.approx(qv.sum(), rel=1e-6)


def test_median_prev_excludes_current_bar():
    v = np.array([1.0] * 20 + [1000.0])
    assert ind.median_prev(v, 20) == pytest.approx(1.0)


def test_obv_cmf_and_rolling_vwap_shapes():
    c = np.array([1.0, 1.1, 1.05, 1.2, 1.2])
    h, l, v = c + 0.1, c - 0.1, np.array([10.0, 20.0, 30.0, 40.0, 50.0])
    assert ind.obv(c, v)[-1] == pytest.approx(20 - 30 + 40)
    cmf = ind.cmf(h, l, c, v, 3)
    assert np.isnan(cmf[:2]).all() and np.isfinite(cmf[-1])
    vwap = ind.rolling_vwap(h, l, c, v, 3)
    assert np.isfinite(vwap[-1])
