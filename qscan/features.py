"""Feature snapshot. Unknown values are None — never fabricated defaults."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from qscan import indicators as ind
from qscan import structure as st
from qscan.config import Config


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _last(arr: np.ndarray) -> float | None:
    return _f(arr[-1]) if arr is not None and arr.size else None


def _aligned(df_a: pd.DataFrame, df_b: pd.DataFrame) -> pd.DataFrame | None:
    if df_a is None or df_b is None or df_a.empty or df_b.empty:
        return None
    j = df_a[["ts", "close"]].merge(df_b[["ts", "close"]], on="ts",
                                   how="inner", suffixes=("_a", "_b"))
    j = j.dropna().sort_values("ts").reset_index(drop=True)
    return j if not j.empty else None


def build_features(df1: pd.DataFrame, df4: pd.DataFrame, btc1: pd.DataFrame | None,
                   cfg: Config, book: dict | None = None, flow: dict | None = None) -> dict[str, Any]:
    F = cfg.get
    o, h, l, c = (df1[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    v, qv = df1["volume"].to_numpy(float), df1["quote_volume"].to_numpy(float)
    n = c.size
    close = float(c[-1])

    atr_n, rsi_n, adx_n = F("features.atr_period"), F("features.rsi_period"), F("features.adx_period")
    ef, es, et = F("features.ema_fast"), F("features.ema_slow"), F("features.ema_trend")
    pw = F("features.percentile_window")

    a = ind.atr(h, l, c, atr_n)
    atr_v = _last(a)
    r = ind.rsi(c, rsi_n)
    d = ind.adx(h, l, c, adx_n)
    e_f, e_s, e_t = ind.ema(c, ef), ind.ema(c, es), ind.ema(c, et)
    bb = ind.bollinger(c, F("features.bb_period"), F("features.bb_k"))
    sq = ind.squeeze(c, h, l, F("features.bb_period"), F("features.bb_k"),
                     F("features.kc_period"), F("features.kc_mult"))
    er = ind.efficiency_ratio(c, F("features.er_period"))
    slope, r2 = ind.linreg_slope_r2(c, F("features.slope_window"))

    # --- volume: quote-denominated, robust baseline, current bar excluded ---
    rw = F("features.rvol_window")
    base_med = ind.median_prev(qv, rw)
    rvol = (qv[-1] / base_med) if (base_med and base_med > 0) else None
    rvol_series = np.full(n, np.nan)
    if n > rw:
        med = pd.Series(qv).rolling(rw, min_periods=rw).median().shift(1).to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            rvol_series = np.where(med > 0, qv / med, np.nan)
    rvol_z = ind.zscore(rvol_series, pw)

    # --- location / anatomy of the signal bar ---
    rng = float(h[-1] - l[-1])
    clv = ((close - l[-1]) - (h[-1] - close)) / rng if rng > 0 else None
    close_loc = (close - l[-1]) / rng if rng > 0 else None
    body_ratio = abs(close - float(o[-1])) / rng if rng > 0 else None
    upper_wick = (h[-1] - max(close, float(o[-1]))) / rng if rng > 0 else None

    # --- point-in-time structure ---
    k = F("features.pivot_k")
    lb = min(F("features.level_lookback"), n)
    piv_all = st.find_pivots(h[-lb:], l[-lb:], k)
    piv = [st.Pivot(p.idx + (n - lb), p.price, p.kind, p.confirmed_idx + (n - lb))
           for p in piv_all]
    piv = st.confirmed(piv, n - 1)
    struct = st.structure_state(piv, close)

    atr_ref = atr_v if atr_v else close * 0.01  # ONLY for level clustering tolerance
    hi_lv = st.cluster_levels(piv, atr_ref, F("features.level_tol_atr"), "H", n)
    lo_lv = st.cluster_levels(piv, atr_ref, F("features.level_tol_atr"), "L", n)
    res = st.pick_resistance(hi_lv, close)
    sup = st.pick_support(lo_lv, close)
    nxt = st.next_resistance(hi_lv, res.price) if res else st.next_resistance(hi_lv, close)

    # --- volume profile / value area ---
    plb = min(F("features.profile_lookback"), n)
    prof = ind.volume_profile(h[-plb:], l[-plb:], qv[-plb:],
                              F("features.profile_bins"), F("features.value_area_pct"))

    # --- anchored VWAP from the last confirmed swing low ---
    avwap_v = avwap_sd = None
    sl_idx = struct["swing_low_idx"]
    if sl_idx is not None and 0 <= sl_idx < n - 1:
        av = ind.anchored_vwap(h, l, c, qv, int(sl_idx))
        if av is not None:
            avwap_v, avwap_sd = _last(av["vwap"]), _last(av["sd"])

    vwap20 = _last(ind.rolling_vwap(h, l, c, qv, 20))

    # --- Wyckoff effort vs result (real absorption, not a tautology) ---
    aw = F("features.absorption_window")
    absorption = None
    effort_pct = result_atr = None
    if n > aw + 2 and atr_v and atr_v > 0:
        seg_q = qv[-aw:]
        effort_pct = ind.percentile_rank(
            pd.Series(qv).rolling(aw, min_periods=aw).sum().to_numpy(), pw)
        result_atr = abs(close - float(c[-aw - 1])) / atr_v
        if effort_pct is not None and clv is not None:
            e = effort_pct / 100.0
            r_norm = float(np.clip(result_atr / 1.5, 0.0, 1.0))
            absorption = float(np.clip(e * (1.0 - r_norm) * max(0.0, (clv + 1.0) / 2.0), 0.0, 1.0))

    # --- liquidity sweep below structural support ---
    sweep = None
    if sup is not None and atr_v:
        sweep = st.detect_sweep(h, l, c, sup.price, atr_v, F("features.sweep_lookback"), rvol_series)

    # --- volatility contraction, equal-length windows (no length bias) ---
    contraction = None
    if n >= 40:
        r_now = (h[-20:].max() - l[-20:].min()) / max(l[-20:].min(), 1e-12)
        r_prev = (h[-40:-20].max() - l[-40:-20].min()) / max(l[-40:-20].min(), 1e-12)
        contraction = float(r_now / r_prev) if r_prev > 0 else None

    depths = st.pullback_depths(piv)
    vcp_ratio = (depths[-1] / depths[-2]) if len(depths) >= 2 and depths[-2] > 0 else None

    # --- relative strength vs BTC (log, timestamp-aligned, None on failure) ---
    rs = rs_resid = beta = None
    rs_valid = False
    j = _aligned(df1, btc1) if btc1 is not None else None
    rsw = F("features.rs_window")
    if j is not None and len(j) > rsw and int(j["ts"].iloc[-1]) == int(df1["ts"].iloc[-1]):
        ca = j["close_a"].to_numpy(float)
        cb = j["close_b"].to_numpy(float)
        if ca[-1] > 0 and ca[-rsw - 1] > 0 and cb[-1] > 0 and cb[-rsw - 1] > 0:
            rs = float((np.log(ca[-1] / ca[-rsw - 1]) - np.log(cb[-1] / cb[-rsw - 1])) * 100.0)
            rs_valid = True
        bw = F("features.beta_window")
        if len(j) > bw + 1:
            ra = np.diff(np.log(ca[-(bw + 1):]))
            rb = np.diff(np.log(cb[-(bw + 1):]))
            beta, alpha = ind.beta_alpha(ra, rb)
            if np.isfinite(beta) and np.isfinite(alpha):
                rs_resid = float(alpha * rsw * 100.0)

    # --- 4h context (closed bars only) ---
    c4 = df4["close"].to_numpy(float)
    h4, l4 = df4["high"].to_numpy(float), df4["low"].to_numpy(float)
    e4f, e4s = ind.ema(c4, ef), ind.ema(c4, es)
    d4 = ind.adx(h4, l4, c4, adx_n)
    atr4 = _last(ind.atr(h4, l4, c4, atr_n))

    # --- extension measured from STRUCTURE, not the absolute window low ---
    ext_atr = ext_pct = None
    ref_low = struct["swing_low"] or (sup.price if sup else None)
    if ref_low and ref_low > 0:
        ext_pct = (close - ref_low) / ref_low * 100.0
        if atr_v and atr_v > 0:
            ext_atr = (close - ref_low) / atr_v
    dist_res_atr = ((res.price - close) / atr_v) if (res and atr_v and atr_v > 0) else None
    dist_ema_atr = ((close - e_f[-1]) / atr_v) if (atr_v and atr_v > 0 and np.isfinite(e_f[-1])) else None

    feat: dict[str, Any] = {
        "close": close,
        "last_ts": int(df1["ts"].iloc[-1]),
        "n_bars_1h": n,
        "n_bars_4h": int(len(df4)),
        "quote_volume_bar_usd": _f(qv[-1]),
        "atr": atr_v,
        "atr_pct": (atr_v / close * 100.0) if atr_v else None,
        "atr_pct_percentile": ind.percentile_rank(a / c * 100.0, pw) if atr_v else None,
        "rsi": _last(r),
        "rsi_slope3": (_f(r[-1] - r[-4]) if r.size >= 4 and np.isfinite(r[-4]) else None),
        "adx": _last(d["adx"]),
        "di_spread": (_f(d["plus_di"][-1] - d["minus_di"][-1])
                      if np.isfinite(d["plus_di"][-1]) and np.isfinite(d["minus_di"][-1]) else None),
        "ema_fast": _last(e_f), "ema_slow": _last(e_s), "ema_trend": _last(e_t),
        "above_ema_fast": bool(close > e_f[-1]) if np.isfinite(e_f[-1]) else None,
        "above_ema_slow": bool(close > e_s[-1]) if np.isfinite(e_s[-1]) else None,
        "above_ema_trend": bool(close > e_t[-1]) if np.isfinite(e_t[-1]) else None,
        "ema_stack_up": (bool(e_f[-1] > e_s[-1] > e_t[-1])
                         if np.isfinite(e_f[-1]) and np.isfinite(e_s[-1]) and np.isfinite(e_t[-1]) else None),
        "bb_width": _last(bb["width"]),
        "bb_width_percentile": ind.percentile_rank(bb["width"], pw),
        "squeeze_on": bool(sq["on"]),
        "squeeze_bars": int(sq["bars"]),
        "efficiency_ratio": _last(er),
        "slope_pct_per_bar": _f(slope),
        "trend_r2": _f(r2),
        "rvol": _f(rvol),
        "rvol_z": _f(rvol_z),
        "rvol_percentile": ind.percentile_rank(rvol_series, pw),
        "obv_slope": _f(ind.linreg_slope_r2(np.maximum(ind.obv(c, qv)[-30:], 1e-9), 30)[0]),
        "cmf": _last(ind.cmf(h, l, c, qv, 20)),
        "mfi": _last(ind.mfi(h, l, c, qv, 14)),
        "clv": _f(clv),
        "close_location": _f(close_loc),
        "body_ratio": _f(body_ratio),
        "upper_wick_ratio": _f(upper_wick),
        "range_contraction_ratio": _f(contraction),
        "vcp_pullback_ratio": _f(vcp_ratio),
        "pullback_depths": [round(x, 3) for x in depths[-4:]],
        "structure": struct,
        "resistance": res.price if res else None,
        "resistance_touches": res.touches if res else None,
        "resistance_strength": res.strength if res else None,
        "support": sup.price if sup else None,
        "support_touches": sup.touches if sup else None,
        "next_resistance": nxt.price if nxt else None,
        "next_resistance_touches": nxt.touches if nxt else None,
        "headroom_pct": ((nxt.price - close) / close * 100.0) if nxt else None,
        "dist_to_resistance_atr": _f(dist_res_atr),
        "extension_from_swing_pct": _f(ext_pct),
        "extension_from_swing_atr": _f(ext_atr),
        "dist_above_ema_atr": _f(dist_ema_atr),
        "poc": prof["poc"] if prof else None,
        "vah": prof["vah"] if prof else None,
        "val": prof["val"] if prof else None,
        "above_value_area": bool(close > prof["vah"]) if prof else None,
        "inside_value_area": bool(prof["val"] <= close <= prof["vah"]) if prof else None,
        "avwap_from_swing_low": avwap_v,
        "avwap_sigma": avwap_sd,
        "above_avwap": bool(close > avwap_v) if avwap_v else None,
        "avwap_z": _f((close - avwap_v) / avwap_sd) if (avwap_v and avwap_sd and avwap_sd > 0) else None,
        "vwap20": vwap20,
        "absorption_score": _f(absorption),
        "effort_percentile": _f(effort_pct),
        "result_atr": _f(result_atr),
        "sweep": sweep,
        "rs_vs_btc_pct": _f(rs),
        "rs_valid": bool(rs_valid),
        "beta_btc": _f(beta),
        "residual_alpha_pct": _f(rs_resid),
        "atr_4h": atr4,
        "close_4h": _f(c4[-1]),
        "above_ema_fast_4h": bool(c4[-1] > e4f[-1]) if np.isfinite(e4f[-1]) else None,
        "ema_stack_up_4h": bool(e4f[-1] > e4s[-1]) if np.isfinite(e4f[-1]) and np.isfinite(e4s[-1]) else None,
        "adx_4h": _last(d4["adx"]),
        "book": book,
        "flow": flow,
    }
    return feat
