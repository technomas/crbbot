"""Golden-value and invariant tests. These are the tests the legacy system lacked."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from qscan import indicators as ind
from qscan import structure as st
from qscan.microstructure import order_book_metrics

# Wilder's canonical RSI reference series (New Concepts in Technical Trading Systems).
WILDER = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
          45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
          46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18, 44.22, 44.57,
          43.42, 42.66, 43.13]


def test_rsi_wilder_golden():
    r = ind.rsi(WILDER, 14)
    assert r[14] == pytest.approx(70.4642, abs=1e-3)
    assert r[15] == pytest.approx(66.2496, abs=1e-2)
    assert r[16] == pytest.approx(66.4809, abs=1e-2)


def test_rsi_warmup_is_nan_not_50():
    r = ind.rsi(WILDER, 14)
    assert np.isnan(r[:14]).all(), "warm-up must stay NaN (legacy filled 50.0)"


def test_rsi_is_not_cutler():
    """SMA-based (Cutler) RSI must differ from Wilder RSI on the same data."""
    c = np.asarray(WILDER)
    d = np.diff(c)
    g = pd.Series(np.where(d > 0, d, 0.0)).rolling(14).mean().to_numpy()
    lo = pd.Series(np.where(d < 0, -d, 0.0)).rolling(14).mean().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        cutler = 100 - 100 / (1 + g / lo)
    assert abs(ind.rsi(c, 14)[-1] - cutler[-1]) > 0.5


def test_rsi_monotonic_edges():
    up = np.arange(1.0, 60.0)
    dn = up[::-1].copy()
    flat = np.full(60, 10.0)
    assert ind.rsi(up, 14)[-1] == pytest.approx(100.0)
    assert ind.rsi(dn, 14)[-1] == pytest.approx(0.0)
    assert ind.rsi(flat, 14)[-1] == pytest.approx(50.0)


def test_atr_wilder_constant_range():
    n = 120
    c = np.full(n, 100.0)
    h, l = c + 1.0, c - 1.0
    a = ind.atr(h, l, c, 14)
    assert np.isnan(a[:13]).all()
    assert a[-1] == pytest.approx(2.0, abs=1e-9)


def test_atr_differs_from_sma_of_tr():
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


def test_efficiency_ratio_extremes():
    straight = np.arange(1.0, 60.0)
    assert ind.efficiency_ratio(straight, 20)[-1] == pytest.approx(1.0)
    zig = np.array([100.0, 101.0] * 40)
    assert ind.efficiency_ratio(zig, 20)[-1] < 0.1


def test_pivots_are_point_in_time():
    rng = np.random.default_rng(11)
    c = 100 + np.cumsum(rng.normal(0, 1.0, 200))
    h, l = c + 0.8, c - 0.8
    k = 3
    piv = st.find_pivots(h, l, k)
    assert piv, "expected pivots"
    for p in piv:
        assert p.confirmed_idx == p.idx + k
        assert p.confirmed_idx <= len(c) - 1
    # A pivot must never be knowable before its confirmation bar.
    assert st.confirmed(piv, 50) == [p for p in piv if p.idx + k <= 50]


def test_equal_window_contraction_has_no_length_bias():
    """Legacy compared 20-bar range to 40-bar range => almost always 'contraction'."""
    rng = np.random.default_rng(5)
    hits_legacy = hits_new = 0
    trials = 300
    for _ in range(trials):
        c = 100 + np.cumsum(rng.normal(0, 1.0, 80))
        h, l = c + 0.5, c - 0.5
        r20 = (h[-20:].max() - l[-20:].min()) / l[-20:].min()
        r40 = (h[-60:-20].max() - l[-60:-20].min()) / l[-60:-20].min()
        r20p = (h[-40:-20].max() - l[-40:-20].min()) / l[-40:-20].min()
        hits_legacy += int(r20 < r40 * 0.85)
        hits_new += int(r20 < r20p * 0.85)
    assert hits_legacy / trials > 0.60, "legacy rule is biased toward True"
    assert hits_new / trials < 0.55, "equal-length windows must be ~unbiased"


def test_book_impact_uses_best_ask_not_mid():
    raw = {"bids": [["99", "10"]], "asks": [["101", "10"], ["102", "10"]]}
    m = order_book_metrics(raw, band_pct=1.0, probe_notional=500.0)
    assert m is not None
    # 500 USD fills entirely at 101 => pure impact must be exactly 0.
    assert m["full_fill"] is True
    assert m["buy_impact_pct"] == pytest.approx(0.0, abs=1e-9)
    assert m["buy_exec_cost_pct"] == pytest.approx(1.0, abs=1e-9)  # half spread vs mid
    assert m["spread_pct"] == pytest.approx(2.0, abs=1e-9)


def test_book_partial_fill_is_reported_not_sentinel():
    raw = {"bids": [["99", "1"]], "asks": [["101", "1"]]}
    m = order_book_metrics(raw, band_pct=1.0, probe_notional=1000.0)
    assert m["full_fill"] is False
    assert m["filled_notional_usd"] == pytest.approx(101.0)
    assert m["buy_impact_pct"] != 999.0


def test_crossed_book_rejected():
    assert order_book_metrics({"bids": [["101", "1"]], "asks": [["100", "1"]]}, 1.0, 100.0) is None


def test_volume_profile_value_area_contains_poc():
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
