"""Causal multi-timeframe feature engine.

Every value at a decision time `asof_ms` uses only candles whose close time is
less than or equal to `asof_ms`. Pivots are filtered by `confirmed_idx`, so a
swing that is only known k bars later never appears early.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from scanner import indicators as ind
from scanner import structure as st
from scanner.config import Config
from scanner.exchange import tf_ms

BIAS_BULL = "BULL"
BIAS_BEAR = "BEAR"
BIAS_NEUTRAL = "NEUTRAL"


def _f(value: Any) -> float | None:
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _tail_value(arr: np.ndarray, idx: int, offset: int = 0) -> float | None:
    j = idx - offset
    if j < 0 or j >= arr.size:
        return None
    return _f(arr[j])


def _pct_rank(arr: np.ndarray, idx: int, window: int) -> float | None:
    if idx < 0:
        return None
    seg = arr[max(0, idx - window + 1):idx + 1]
    seg = seg[np.isfinite(seg)]
    if seg.size < 8:
        return None
    return float((seg <= seg[-1]).mean() * 100.0)


def _bias(close: float, fast: float | None, slow: float | None, trend: str) -> str:
    bull = int(close > fast) if fast is not None else 0
    bear = int(close < fast) if fast is not None else 0
    if fast is not None and slow is not None:
        bull += int(fast > slow)
        bear += int(fast < slow)
    bull += int(trend == "UP")
    bear += int(trend == "DOWN")
    if bull >= 2 and bull > bear:
        return BIAS_BULL
    if bear >= 2 and bear > bull:
        return BIAS_BEAR
    return BIAS_NEUTRAL


class FeatureEngine:
    """Pre-computes causal indicator arrays and serves point-in-time snapshots."""

    def __init__(self, frames: dict[str, pd.DataFrame], benchmarks: dict[str, dict[str, pd.DataFrame]] | None,
                 cfg: Config, *, source: str = "live"):
        self.cfg = cfg
        self.source = source
        self.frames = {tf: (df.copy() if df is not None else pd.DataFrame()) for tf, df in frames.items()}
        self.benchmarks = benchmarks or {}
        self._arrays: dict[str, dict[str, Any]] = {}
        self._pivots: dict[str, list[st.Pivot]] = {}
        self._ctx_cache: dict[tuple[str, int], dict[str, Any]] = {}
        self._profile_cache: dict[tuple[str, int], dict[str, Any] | None] = {}
        self._avwap_cache: dict[tuple[str, int, int], tuple[float | None, float | None]] = {}
        self._prepare()

    def _prepare(self) -> None:
        for tf, df in self.frames.items():
            if df is None or df.empty:
                self._arrays[tf] = {"empty": True, "n": 0}
                self._pivots[tf] = []
                continue
            d = df.sort_values("ts").reset_index(drop=True)
            n = len(d)
            o = d["open"].to_numpy(float)
            h = d["high"].to_numpy(float)
            l = d["low"].to_numpy(float)
            c = d["close"].to_numpy(float)
            v = d["volume"].to_numpy(float)
            qv = d["quote_volume"].to_numpy(float)
            ts = d["ts"].to_numpy(dtype=np.int64)
            close_time = d["close_time"].to_numpy(dtype=np.int64) if "close_time" in d else ts + tf_ms(tf) - 1
            atr_n = self.cfg.integer("features.atr_period")
            rsi_n = self.cfg.integer("features.rsi_period")
            adx_n = self.cfg.integer("features.adx_period")
            ef = self.cfg.integer("features.ema_fast")
            es = self.cfg.integer("features.ema_slow")
            et = self.cfg.integer("features.ema_trend")
            rvol_w = self.cfg.integer("features.rvol_window")
            bb_n = self.cfg.integer("features.bb_period")
            bb_k = self.cfg.num("features.bb_k")
            med = pd.Series(qv).rolling(rvol_w, min_periods=rvol_w).median().shift(1).to_numpy()
            with np.errstate(divide="ignore", invalid="ignore"):
                rvol_series = np.where(med > 0, qv / med, np.nan)
            k = self.cfg.integer("features.pivot_k")
            self._arrays[tf] = {
                "empty": False, "n": n, "ts": ts, "close_time": close_time,
                "o": o, "h": h, "l": l, "c": c, "v": v, "qv": qv,
                "atr": ind.atr(h, l, c, atr_n), "rsi": ind.rsi(c, rsi_n),
                "adx": ind.adx(h, l, c, adx_n),
                "ema_fast": ind.ema(c, ef), "ema_slow": ind.ema(c, es), "ema_trend": ind.ema(c, et),
                "ema_50": ind.ema(c, 50), "ema_200": ind.ema(c, 200),
                "bb": ind.bollinger(c, bb_n, bb_k),
                "squeeze": ind.squeeze(c, h, l, bb_n, bb_k,
                                       self.cfg.integer("features.bb_period"), 1.5),
                "macd": ind.macd(c, self.cfg.integer("features.macd_fast"),
                                 self.cfg.integer("features.macd_slow"),
                                 self.cfg.integer("features.macd_signal")),
                "er": ind.efficiency_ratio(c, 20),
                "obv": ind.obv(c, qv), "cmf": ind.cmf(h, l, c, qv, 20),
                "mfi": ind.mfi(h, l, c, qv, 14),
                "roc12": ind.roc(c, 12), "roc3": ind.roc(c, 3),
                "rvol_series": rvol_series,
            }
            self._pivots[tf] = st.find_pivots(h, l, k)

    def _idx(self, tf: str, asof_ms: int) -> int:
        a = self._arrays.get(tf)
        if not a or a.get("empty"):
            return -1
        ct = a["close_time"]
        return int(np.searchsorted(ct, int(asof_ms), side="right")) - 1

    def _benchmark_bars(self, key: str, tf: str) -> dict[str, Any] | None:
        frames = self.benchmarks.get(key, {})
        df = frames.get(tf)
        if df is None or df.empty:
            return None
        close_time = df["close_time"].to_numpy(dtype=np.int64) if "close_time" in df else df["ts"].to_numpy(np.int64) + tf_ms(tf) - 1
        return {"ts": df["ts"].to_numpy(np.int64), "close": df["close"].to_numpy(float),
                "close_time": close_time, "ts_map": {int(t): i for i, t in enumerate(df["ts"].to_numpy(np.int64))}}

    def _rs(self, tf: str, idx: int, bench_key: str, periods: int) -> float | None:
        if idx < 0:
            return None
        a = self._arrays.get(tf, {})
        if a.get("empty"):
            return None
        bench = self._benchmark_bars(bench_key, tf)
        if bench is None:
            return None
        ts = a["ts"]
        if idx - periods < 0:
            return None
        t0, t1 = int(ts[idx - periods]), int(ts[idx])
        bench_now = int(bench["close_time"][-1]) if bench["close_time"].size else -1
        if t1 > bench_now:
            return None
        j0 = bench["ts_map"].get(t0)
        j1 = bench["ts_map"].get(t1)
        if j0 is None or j1 is None:
            return None
        c0, c1 = float(a["c"][idx - periods]), float(a["c"][idx])
        b0, b1 = float(bench["close"][j0]), float(bench["close"][j1])
        if min(c0, c1, b0, b1) <= 0:
            return None
        return float((np.log(c1 / c0) - np.log(b1 / b0)) * 100.0)

    def _beta(self, tf: str, idx: int, bench_key: str, window: int) -> float | None:
        if idx < window:
            return None
        a = self._arrays.get(tf, {})
        bench = self._benchmark_bars(bench_key, tf)
        if a.get("empty") or bench is None:
            return None
        ts = a["ts"]
        c = a["c"]
        coin_ret = []
        bench_ret = []
        for j in range(idx - window + 1, idx + 1):
            t_prev, t_now = int(ts[j - 1]), int(ts[j])
            b_prev, b_now = bench["ts_map"].get(t_prev), bench["ts_map"].get(t_now)
            if b_prev is None or b_now is None:
                continue
            cp, cn = float(c[j - 1]), float(c[j])
            bp, bn = float(bench["close"][b_prev]), float(bench["close"][b_now])
            if min(cp, cn, bp, bn) <= 0:
                continue
            coin_ret.append(np.log(cn / cp))
            bench_ret.append(np.log(bn / bp))
        if len(coin_ret) < 30:
            return None
        beta, _ = ind.beta_alpha(np.asarray(coin_ret), np.asarray(bench_ret))
        return _f(beta)

    def _profile(self, tf: str, idx: int) -> dict[str, Any] | None:
        key = (tf, idx)
        if key in self._profile_cache:
            return self._profile_cache[key]
        a = self._arrays.get(tf, {})
        if a.get("empty") or idx < 20:
            self._profile_cache[key] = None
            return None
        lb = min(self.cfg.integer("features.profile_lookback"), idx + 1)
        prof = ind.volume_profile(
            a["h"][idx - lb + 1:idx + 1], a["l"][idx - lb + 1:idx + 1], a["qv"][idx - lb + 1:idx + 1],
            self.cfg.integer("features.profile_bins"), self.cfg.num("features.value_area_pct"),
        )
        self._profile_cache[key] = prof
        return prof

    def _avwap(self, tf: str, idx: int, anchor: int) -> tuple[float | None, float | None]:
        key = (tf, idx, anchor)
        if key in self._avwap_cache:
            return self._avwap_cache[key]
        a = self._arrays.get(tf, {})
        if a.get("empty") or anchor < 0 or anchor >= idx:
            self._avwap_cache[key] = (None, None)
            return None, None
        av = ind.anchored_vwap(a["h"][:idx + 1], a["l"][:idx + 1], a["c"][:idx + 1], a["qv"][:idx + 1], anchor)
        if av is None:
            out = (None, None)
        else:
            out = (_f(av["vwap"][-1]), _f(av["sd"][-1]))
        self._avwap_cache[key] = out
        return out

    def _ctx(self, tf: str, idx: int, *, heavy: bool = True) -> dict[str, Any] | None:
        a = self._arrays.get(tf, {})
        if a.get("empty") or idx < 0 or idx >= a["n"]:
            return None
        key = (tf, idx)
        cached = self._ctx_cache.get(key)
        if cached is not None:
            return cached
        c = a["c"]
        h = a["h"]
        l = a["l"]
        o = a["o"]
        qv = a["qv"]
        close = float(c[idx])
        atr_v = _tail_value(a["atr"], idx)
        atr_pct = (atr_v / close * 100.0) if atr_v and close > 0 else None
        ema_fast = _tail_value(a["ema_fast"], idx)
        ema_slow = _tail_value(a["ema_slow"], idx)
        ema_trend = _tail_value(a["ema_trend"], idx)

        # Structure is computed from pivots confirmed by idx only.
        piv = [p for p in self._pivots[tf] if p.confirmed_idx <= idx]
        struct = st.structure_state(piv, close)
        atr_ref = atr_v if atr_v and atr_v > 0 else close * 0.01
        hi_lv = st.cluster_levels(piv, atr_ref, self.cfg.num("features.level_tol_atr"), "H", idx + 1)
        lo_lv = st.cluster_levels(piv, atr_ref, self.cfg.num("features.level_tol_atr"), "L", idx + 1)
        res = st.pick_resistance(hi_lv, close)
        sup = st.pick_support(lo_lv, close)
        prev_close = float(c[idx - 1]) if idx > 0 else None
        broken = st.pick_resistance(hi_lv, prev_close) if prev_close is not None else None
        nxt = st.next_resistance(hi_lv, res.price) if res else None

        # Equal-length contraction windows (no 20-vs-40 length bias).
        w = self.cfg.integer("features.contraction_window")
        range_ratio = None
        if idx + 1 >= 2 * w:
            r_now = (h[idx - w + 1:idx + 1].max() - l[idx - w + 1:idx + 1].min()) / max(l[idx - w + 1:idx + 1].min(), 1e-12)
            r_prev = (h[idx - 2 * w + 1:idx - w + 1].max() - l[idx - 2 * w + 1:idx - w + 1].min()) / max(l[idx - 2 * w + 1:idx - w + 1].min(), 1e-12)
            range_ratio = float(r_now / r_prev) if r_prev > 0 else None
        atr_arr = a["atr"]
        atr_ratio = None
        if idx >= 29:
            a_now = float(np.nanmean(atr_arr[idx - 9:idx + 1]))
            a_prev = float(np.nanmean(atr_arr[idx - 29:idx - 9]))
            atr_ratio = float(a_now / a_prev) if np.isfinite(a_now) and np.isfinite(a_prev) and a_prev > 0 else None
        dryup_ratio = None
        if idx >= 19:
            v_now = float(np.mean(qv[idx - 9:idx + 1]))
            v_prev = float(np.mean(qv[idx - 19:idx - 9]))
            dryup_ratio = float(v_now / v_prev) if v_prev > 0 else None

        rvol = _tail_value(a["rvol_series"], idx)
        rvol_pct = _pct_rank(a["rvol_series"], idx, self.cfg.integer("features.percentile_window"))
        atr_pct_series = np.divide(a["atr"], c, out=np.full(c.size, np.nan), where=c > 0) * 100.0
        atr_pct_pct = _pct_rank(atr_pct_series, idx, self.cfg.integer("features.percentile_window"))
        bb = a["bb"]
        bb_width = _tail_value(bb["width"], idx)
        bb_width_pct = _pct_rank(bb["width"], idx, self.cfg.integer("features.percentile_window"))

        rng = float(h[idx] - l[idx])
        clv = ((close - l[idx]) - (h[idx] - close)) / rng if rng > 0 else None
        close_location = (close - l[idx]) / rng if rng > 0 else None
        body_ratio = abs(close - float(o[idx])) / rng if rng > 0 else None
        upper_wick = (h[idx] - max(close, float(o[idx]))) / rng if rng > 0 else None
        candle_range_pct = rng / float(l[idx]) * 100.0 if l[idx] > 0 else None

        # Absorption: high effort (quote-volume percentile) with limited result (ATR-normalised move).
        aw = max(4, min(24, int(round(self.cfg.integer("features.absorption_window") * 3_600_000 / tf_ms(tf)))))
        absorption = None
        effort_pct = result_atr = None
        if idx > aw + 2 and atr_v and atr_v > 0:
            qv_sum_series = pd.Series(qv).rolling(aw, min_periods=aw).sum().to_numpy()
            effort_pct = _pct_rank(qv_sum_series, idx, self.cfg.integer("features.percentile_window"))
            result_atr = abs(close - float(c[idx - aw])) / atr_v
            if effort_pct is not None and clv is not None:
                effort = effort_pct / 100.0
                result_norm = float(np.clip(result_atr / 1.5, 0.0, 1.0))
                absorption = float(np.clip(effort * (1.0 - result_norm) * max(0.0, (clv + 1.0) / 2.0), 0.0, 1.0))

        sweep = None
        if sup is not None and atr_v and atr_v > 0:
            sweep = st.detect_sweep(h, l, c, sup.price, atr_v, self.cfg.integer("features.sweep_lookback"),
                                     a["rvol_series"])

        depths = st.pullback_depths(piv)
        vcp_ratio = (depths[-1] / depths[-2]) if len(depths) >= 2 and depths[-2] > 0 else None

        profile = self._profile(tf, idx) if heavy and tf == "4h" else None
        above_value_area = inside_value_area = None
        if profile:
            above_value_area = bool(close > profile["vah"])
            inside_value_area = bool(profile["val"] <= close <= profile["vah"])

        adx_d = a["adx"]
        plus_di = _tail_value(adx_d["plus_di"], idx)
        minus_di = _tail_value(adx_d["minus_di"], idx)
        di_spread = (plus_di - minus_di) if plus_di is not None and minus_di is not None else None
        rsi_v = _tail_value(a["rsi"], idx)
        rsi_prev3 = _tail_value(a["rsi"], idx, 3)
        rsi_slope3 = (rsi_v - rsi_prev3) if rsi_v is not None and rsi_prev3 is not None else None
        macd = a["macd"]
        macd_hist = _tail_value(macd["hist"], idx)
        macd_hist_prev3 = _tail_value(macd["hist"], idx, 3)
        macd_hist_slope3 = (macd_hist - macd_hist_prev3) if macd_hist is not None and macd_hist_prev3 is not None else None
        macd_line = _tail_value(macd["line"], idx)
        macd_signal = _tail_value(macd["signal"], idx)
        roc12 = _tail_value(a["roc12"], idx)
        roc3 = _tail_value(a["roc3"], idx)
        mom_accel = (roc3 / 3.0 - roc12 / 12.0) if roc3 is not None and roc12 is not None else None

        obv = a["obv"]
        obv_slope = None
        if idx >= 30:
            slope, _ = ind.linreg_slope_r2(obv[idx - 29:idx + 1], 30)
            obv_slope = _f(slope)

        trend = struct["trend"]
        if tf == "1d":
            bias = _bias(close, _tail_value(a["ema_50"], idx), _tail_value(a["ema_200"], idx), trend)
        else:
            bias = _bias(close, ema_fast, ema_slow, trend)

        ctx = {
            "tf": tf, "idx": idx, "ts": int(a["ts"][idx]), "close": close, "n": idx + 1,
            "atr": atr_v, "atr_pct": atr_pct, "atr_pct_percentile": atr_pct_pct,
            "ema_fast": ema_fast, "ema_slow": ema_slow, "ema_trend": ema_trend,
            "ema_50": _tail_value(a["ema_50"], idx), "ema_200": _tail_value(a["ema_200"], idx),
            "above_ema_fast": (close > ema_fast) if ema_fast is not None else None,
            "above_ema_slow": (close > ema_slow) if ema_slow is not None else None,
            "above_ema_trend": (close > ema_trend) if ema_trend is not None else None,
            "ema_stack_up": (ema_fast > ema_slow > ema_trend) if (ema_fast is not None and ema_slow is not None and ema_trend is not None) else None,
            "rsi": rsi_v, "rsi_slope3": rsi_slope3,
            "adx": _tail_value(adx_d["adx"], idx), "plus_di": plus_di, "minus_di": minus_di, "di_spread": di_spread,
            "macd_line": macd_line, "macd_signal": macd_signal, "macd_hist": macd_hist,
            "macd_hist_slope3": macd_hist_slope3,
            "macd_above": (macd_line > macd_signal) if macd_line is not None and macd_signal is not None else None,
            "roc3": roc3, "roc12": roc12, "momentum_accel": mom_accel,
            "bb_width": bb_width, "bb_width_percentile": bb_width_pct,
            "squeeze_on": bool(a["squeeze"]["on"]) if idx == a["n"] - 1 else None,
            "efficiency_ratio": _tail_value(a["er"], idx),
            "rvol": rvol, "rvol_percentile": rvol_pct,
            "obv_slope": obv_slope, "cmf": _tail_value(a["cmf"], idx), "mfi": _tail_value(a["mfi"], idx),
            "structure": struct, "bias": bias,
            "resistance": res.price if res else None,
            "resistance_touches": res.touches if res else None,
            "resistance_strength": res.strength if res else None,
            "prior_resistance": broken.price if broken else None,
            "prior_resistance_touches": broken.touches if broken else None,
            "support": sup.price if sup else None,
            "support_touches": sup.touches if sup else None,
            "next_resistance": nxt.price if nxt else None,
            "next_resistance_touches": nxt.touches if nxt else None,
            "headroom_pct": ((nxt.price - close) / close * 100.0) if nxt and close > 0 else None,
            "distance_to_resistance_atr": (((res.price - close) / atr_v) if res and atr_v and atr_v > 0 else None),
            "distance_to_resistance_pct": (((res.price - close) / close * 100.0) if res and close > 0 else None),
            "breakout_margin_atr": (((close - broken.price) / atr_v) if broken and atr_v and atr_v > 0 else None),
            "breakout_margin_pct": (((close - broken.price) / broken.price * 100.0) if broken and broken.price > 0 else None),
            "range_contraction_ratio": range_ratio, "atr_contraction_ratio": atr_ratio,
            "volume_dryup_ratio": dryup_ratio,
            "absorption_score": absorption, "effort_percentile": effort_pct, "result_atr": result_atr,
            "sweep": sweep, "vcp_pullback_ratio": _f(vcp_ratio),
            "pullback_depths": [round(x, 3) for x in depths[-4:]],
            "clv": _f(clv), "close_location": _f(close_location), "body_ratio": _f(body_ratio),
            "upper_wick_ratio": _f(upper_wick), "candle_range_pct": _f(candle_range_pct),
            "poc": profile["poc"] if profile else None,
            "vah": profile["vah"] if profile else None,
            "val": profile["val"] if profile else None,
            "above_value_area": above_value_area, "inside_value_area": inside_value_area,
            "zones": {
                "supply": st.zones_around(res, atr_ref, "supply", idx + 1) if res else None,
                "demand": st.zones_around(sup, atr_ref, "demand", idx + 1) if sup else None,
            },
        }
        self._ctx_cache[key] = ctx
        return ctx

    def snapshot(self, asof_ms: int, *, symbol: str = "", liquidity: dict[str, Any] | None = None,
                 flow: dict[str, Any] | None = None) -> dict[str, Any]:
        """Build a feature snapshot using only candles closed by `asof_ms`."""
        asof_ms = int(asof_ms)
        idxs = {tf: self._idx(tf, asof_ms) for tf in ("1d", "4h", "1h", "15m", "5m")}
        c1d = self._ctx("1d", idxs["1d"]) if idxs["1d"] >= 0 else None
        c4h = self._ctx("4h", idxs["4h"]) if idxs["4h"] >= 0 else None
        c1h = self._ctx("1h", idxs["1h"]) if idxs["1h"] >= 0 else None
        c15 = self._ctx("15m", idxs["15m"], heavy=False) if idxs["15m"] >= 0 else None
        c5 = self._ctx("5m", idxs["5m"], heavy=False) if idxs["5m"] >= 0 else None
        if c1h is None:
            return {"valid": False, "reason": "no closed 1h candle at asof", "asof_ms": asof_ms}

        # Relative strength versus BTC and ETH on aligned timestamps.
        rs: dict[str, float | None] = {}
        for period in self.cfg.get("features.rs_periods"):
            rs[f"rs_btc_{period}"] = self._rs("1h", idxs["1h"], "btc", int(period))
        rs["rs_eth_72"] = self._rs("1h", idxs["1h"], "eth", 72)
        rs["rs_eth_24"] = self._rs("1h", idxs["1h"], "eth", 24)
        rs["beta_btc"] = self._beta("1h", idxs["1h"], "btc", self.cfg.integer("features.variance_window") - 1)

        # Anchored VWAP from the last confirmed 1h swing low (point-in-time).
        avwap_v = avwap_sd = None
        swing_low_idx = c1h["structure"].get("swing_low_idx")
        if swing_low_idx is not None and swing_low_idx < idxs["1h"]:
            avwap_v, avwap_sd = self._avwap("1h", idxs["1h"], int(swing_low_idx))
            if avwap_v is None:
                # Fall back to the last confirmed 4h swing low mapped to its 1h timestamp.
                sl4 = c4h["structure"].get("swing_low_idx") if c4h else None
                a4 = self._arrays.get("4h", {})
                if sl4 is not None and not a4.get("empty") and 0 <= int(sl4) < a4["n"]:
                    anchor_ts = int(a4["ts"][int(sl4)])
                    anchor_idx = int(np.searchsorted(self._arrays["1h"]["ts"], anchor_ts, side="left"))
                    if 0 <= anchor_idx < idxs["1h"]:
                        avwap_v, avwap_sd = self._avwap("1h", idxs["1h"], anchor_idx)

        last_1h = self._arrays["1h"]
        i1 = idxs["1h"]
        if liquidity is None and self.source == "backtest":
            from scanner.liquidity import proxy_liquidity_metrics
            window = pd.DataFrame({
                "high": last_1h["h"][max(0, i1 - 23):i1 + 1],
                "low": last_1h["l"][max(0, i1 - 23):i1 + 1],
                "close": last_1h["c"][max(0, i1 - 23):i1 + 1],
                "quote_volume": last_1h["qv"][max(0, i1 - 23):i1 + 1],
            })
            liquidity = proxy_liquidity_metrics(window, probe_notional=1000.0)

        # Extension is measured from confirmed structure, never from a fabricated low.
        structure_low = c1h["structure"].get("swing_low")
        if structure_low is None and c4h is not None:
            structure_low = c4h["structure"].get("swing_low")
        if structure_low is None:
            structure_low = c1h.get("support")
        runup_pct = ((c1h["close"] - structure_low) / structure_low * 100.0) if structure_low and structure_low > 0 else None
        ext_atr = ((c1h["close"] - structure_low) / c1h["atr"]) if structure_low and c1h["atr"] and c1h["atr"] > 0 else None

        feat: dict[str, Any] = {
            "valid": True, "symbol": symbol, "asof_ms": asof_ms, "source": self.source,
            "close": c1h["close"], "last_ts_1h": c1h["ts"],
            "n_bars": {tf: (self._arrays[tf]["n"] if not self._arrays.get(tf, {}).get("empty") else 0) for tf in self._arrays},
            "idx": idxs, "has_1d": c1d is not None, "has_4h": c4h is not None,
            "has_1h": True, "has_15m": c15 is not None, "has_5m": c5 is not None,
            "tf": {"1d": c1d, "4h": c4h, "1h": c1h, "15m": c15, "5m": c5},
            # 1h base
            "atr": c1h["atr"], "atr_pct": c1h["atr_pct"],
            "rvol": c1h["rvol"], "rvol_percentile": c1h["rvol_percentile"],
            "rsi14": c1h["rsi"], "rsi_slope3": c1h["rsi_slope3"],
            "adx": c1h["adx"], "di_spread": c1h["di_spread"],
            "macd_hist": c1h["macd_hist"], "macd_hist_slope3": c1h["macd_hist_slope3"], "macd_above": c1h["macd_above"],
            "roc3": c1h["roc3"], "roc12": c1h["roc12"], "momentum_accel": c1h["momentum_accel"],
            "cmf": c1h["cmf"], "mfi": c1h["mfi"], "obv_slope": c1h["obv_slope"],
            "efficiency_ratio": c1h["efficiency_ratio"], "bb_width_percentile": c1h["bb_width_percentile"],
            "close_location": c1h["close_location"], "clv": c1h["clv"], "body_ratio": c1h["body_ratio"],
            "upper_wick_ratio": c1h["upper_wick_ratio"], "candle_range_pct": c1h["candle_range_pct"],
            # structure
            "resistance": c1h["resistance"], "support": c1h["support"],
            "next_resistance": c1h["next_resistance"], "prior_resistance": c1h["prior_resistance"],
            "resistance_touches": c1h["resistance_touches"], "support_touches": c1h["support_touches"],
            "prior_resistance_touches": c1h["prior_resistance_touches"],
            "headroom_pct": c1h["headroom_pct"],
            "distance_to_resistance_atr": c1h["distance_to_resistance_atr"],
            "distance_to_resistance_pct": c1h["distance_to_resistance_pct"],
            "breakout_margin_atr": c1h["breakout_margin_atr"], "breakout_margin_pct": c1h["breakout_margin_pct"],
            "swing_low": structure_low, "swing_high": c1h["structure"].get("swing_high"),
            "runup_from_swing_pct": runup_pct, "extension_from_swing_atr": ext_atr,
            "structure_1h": c1h["structure"],
            "resistance_4h": c4h["resistance"] if c4h else None,
            "support_4h": c4h["support"] if c4h else None,
            "structure_4h": c4h["structure"] if c4h else None,
            "structure_1d": c1d["structure"] if c1d else None,
            # accumulation (4h primary, 1h secondary)
            "range_contraction_ratio_4h": c4h["range_contraction_ratio"] if c4h else None,
            "atr_contraction_ratio_4h": c4h["atr_contraction_ratio"] if c4h else None,
            "volume_dryup_ratio_4h": c4h["volume_dryup_ratio"] if c4h else None,
            "absorption_score_4h": c4h["absorption_score"] if c4h else None,
            "effort_percentile_4h": c4h["effort_percentile"] if c4h else None,
            "sweep_4h": c4h["sweep"] if c4h else None,
            "vcp_pullback_ratio_4h": c4h["vcp_pullback_ratio"] if c4h else None,
            "pullback_depths_4h": c4h["pullback_depths"] if c4h else [],
            "range_contraction_ratio_1h": c1h["range_contraction_ratio"],
            "atr_contraction_ratio_1h": c1h["atr_contraction_ratio"],
            "volume_dryup_ratio_1h": c1h["volume_dryup_ratio"],
            "absorption_score_1h": c1h["absorption_score"],
            "rvol_4h": c4h["rvol"] if c4h else None,
            "rvol_percentile_4h": c4h["rvol_percentile"] if c4h else None,
            "cmf_4h": c4h["cmf"] if c4h else None,
            "obv_slope_4h": c4h["obv_slope"] if c4h else None,
            "above_value_area_4h": c4h["above_value_area"] if c4h else None,
            "inside_value_area_4h": c4h["inside_value_area"] if c4h else None,
            # anchored VWAP / VWAP
            "avwap_from_swing_low": avwap_v, "avwap_sigma": avwap_sd,
            "above_avwap": (c1h["close"] > avwap_v) if avwap_v else None,
            "avwap_z": ((c1h["close"] - avwap_v) / avwap_sd) if (avwap_v and avwap_sd and avwap_sd > 0) else None,
            # relative strength
            **rs,
            "rs_valid": any(rs.get(k) is not None for k in ("rs_btc_24", "rs_btc_72", "rs_btc_168")),
            # alignment / timing
            "bias_1d": c1d["bias"] if c1d else None,
            "bias_4h": c4h["bias"] if c4h else None,
            "bias_1h": c1h["bias"],
            "bias_15m": c15["bias"] if c15 else None,
            "bias_5m": c5["bias"] if c5 else None,
            "rvol_15m": c15["rvol"] if c15 else None,
            "rvol_5m": c5["rvol"] if c5 else None,
            "macd_hist_15m": c15["macd_hist"] if c15 else None,
            "macd_hist_slope3_15m": c15["macd_hist_slope3"] if c15 else None,
            "rsi_15m": c15["rsi"] if c15 else None,
            "rsi_slope3_15m": c15["rsi_slope3"] if c15 else None,
            "cmf_15m": c15["cmf"] if c15 else None,
            "rvol_percentile_15m": c15["rvol_percentile"] if c15 else None,
            # liquidity / flow
            "liquidity": liquidity, "flow": flow,
            "ticker_spread_pct": None,
            "quote_volume_24h_usd": (float(np.sum(last_1h["qv"][max(0, i1 - 23):i1 + 1])) if i1 >= 0 else None),
        }
        return feat
