"""Point-in-time structure tests."""

from __future__ import annotations

import numpy as np

from scanner import structure as st


def test_pivots_are_only_known_at_confirmation_bar():
    rng = np.random.default_rng(11)
    c = 100 + np.cumsum(rng.normal(0, 1.0, 200))
    h, l = c + 0.8, c - 0.8
    k = 3
    piv = st.find_pivots(h, l, k)
    assert piv
    for p in piv:
        assert p.confirmed_idx == p.idx + k
        assert p.confirmed_idx <= len(c) - 1
    assert st.confirmed(piv, 50) == [p for p in piv if p.idx + k <= 50]


def test_choch_up_after_downtrend():
    piv = [st.Pivot(10, 100.0, "H", 13), st.Pivot(15, 90.0, "L", 18),
           st.Pivot(25, 97.0, "H", 28), st.Pivot(30, 85.0, "L", 33)]
    # Lower highs and lower lows: DOWN. A close above 97 is a bullish CHoCH.
    state = st.structure_state(piv, 98.0)
    assert state["trend"] == "DOWN"
    assert state["bos_up"] is True
    assert state["choch_up"] is True


def test_swing_high_low_and_bos_down():
    piv = [st.Pivot(5, 90.0, "L", 8), st.Pivot(10, 100.0, "H", 13),
           st.Pivot(15, 95.0, "L", 18), st.Pivot(20, 110.0, "H", 23)]
    state = st.structure_state(piv, 94.0)
    assert state["trend"] == "UP"
    assert state["bos_down"] is True
    assert state["choch_down"] is True


def test_level_clustering_and_picks():
    atr = 1.0
    piv = [st.Pivot(5, 100.0, "H", 8), st.Pivot(20, 100.2, "H", 23),
           st.Pivot(35, 100.1, "H", 38), st.Pivot(10, 95.0, "L", 13)]
    levels = st.cluster_levels(piv, atr, 0.35, "H", 40)
    assert len(levels) == 1 and levels[0].touches == 3
    res = st.pick_resistance(levels, 98.0)
    assert res is not None and res.price == levels[0].price
    sup_levels = st.cluster_levels(piv, atr, 0.35, "L", 40)
    assert st.pick_support(sup_levels, 98.0) is not None


def test_sweep_requires_reclaim_and_volume():
    h = np.array([10.0, 10.0, 10.2, 10.1])
    l = np.array([9.8, 9.7, 9.0, 10.0])
    c = np.array([9.9, 9.9, 10.1, 10.05])
    rvol = np.array([1.0, 1.0, 1.5, 1.0])
    sweep = st.detect_sweep(h, l, c, 9.6, 0.2, 4, rvol, 1.2)
    assert sweep is not None and sweep["bars_ago"] == 1
    assert st.detect_sweep(h, l, c, 9.6, 0.2, 4, np.ones(4), 1.2) is None


def test_pullback_depths_sequence():
    piv = [st.Pivot(0, 100.0, "H", 3), st.Pivot(5, 90.0, "L", 8),
           st.Pivot(10, 105.0, "H", 13), st.Pivot(15, 100.0, "L", 18)]
    depths = st.pullback_depths(piv)
    assert depths[0] == 10.0
    assert depths[1] == (105.0 - 100.0) / 105.0 * 100.0
