"""Numerically correct indicator library.

Hard rules:
  * Wilder family (RSI / ATR / ADX) uses RMA with alpha = 1/n, SMA-seeded.
  * EMA is SMA-seeded to eliminate first-value bias.
  * Warm-up stays NaN. There is NO fillna anywhere in this module.
  * Pure functions: no config, no I/O, no hidden state.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _a(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def _smooth(a: np.ndarray, n: int, alpha: float) -> np.ndarray:
    """SMA-seeded recursive smoother; skips leading NaN warm-up, never fabricates."""
    out = np.full(a.size, np.nan)
    if n < 1 or a.size < n:
        return out
    fin = np.isfinite(a)
    start = -1
    for i in range(a.size - n + 1):
        if fin[i:i + n].all():
            start = i
            break
    if start < 0:
        return out
    out[start + n - 1] = a[start:start + n].mean()
    for i in range(start + n, a.size):
        out[i] = out[i - 1] + alpha * (a[i] - out[i - 1])
    return out


def ema(x, n: int) -> np.ndarray:
    return _smooth(_a(x), n, 2.0 / (n + 1.0))


def rma(x, n: int) -> np.ndarray:
    """Wilder's smoothing."""
    return _smooth(_a(x), n, 1.0 / n)


def sma(x, n: int) -> np.ndarray:
    return pd.Series(_a(x)).rolling(n, min_periods=n).mean().to_numpy()


def true_range(high, low, close) -> np.ndarray:
    h, l, c = _a(high), _a(low), _a(close)
    pc = np.empty_like(c)
    pc[0] = np.nan
    pc[1:] = c[:-1]
    return np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)


def atr(high, low, close, n: int = 14) -> np.ndarray:
    return rma(true_range(high, low, close), n)


def rsi(close, n: int = 14) -> np.ndarray:
    """Wilder RSI. First valid value at index n. Warm-up is NaN."""
    c = _a(close)
    out = np.full(c.size, np.nan)
    if c.size < n + 1:
        return out
    d = np.diff(c)
    gain = np.where(d > 0, d, 0.0)
    loss = np.where(d < 0, -d, 0.0)
    ag, al = rma(gain, n), rma(loss, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        v = 100.0 - 100.0 / (1.0 + ag / al)
    v = np.where((al == 0) & (ag > 0), 100.0, v)
    v = np.where((ag == 0) & (al > 0), 0.0, v)
    v = np.where((ag == 0) & (al == 0), 50.0, v)
    out[1:] = np.where(np.isfinite(ag) & np.isfinite(al), v, np.nan)
    return out


def adx(high, low, close, n: int = 14) -> dict[str, np.ndarray]:
    h, l, c = _a(high), _a(low), _a(close)
    m = h.size
    res = {k: np.full(m, np.nan) for k in ("adx", "plus_di", "minus_di")}
    if m < 2 * n + 1:
        return res
    up = h[1:] - h[:-1]
    dn = l[:-1] - l[1:]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = true_range(h, l, c)[1:]
    a, p, q = rma(tr, n), rma(pdm, n), rma(mdm, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi = 100.0 * p / a
        mdi = 100.0 * q / a
        s = pdi + mdi
        dx = 100.0 * np.abs(pdi - mdi) / s
    dx = np.where(s > 0, dx, 0.0)
    dx = np.where(np.isfinite(pdi) & np.isfinite(mdi), dx, np.nan)
    res["adx"][1:] = rma(dx, n)
    res["plus_di"][1:] = pdi
    res["minus_di"][1:] = mdi
    return res


def bollinger(close, n: int = 20, k: float = 2.0) -> dict[str, np.ndarray]:
    s = pd.Series(_a(close))
    mid = s.rolling(n, min_periods=n).mean()
    sd = s.rolling(n, min_periods=n).std(ddof=0)
    up, lo = mid + k * sd, mid - k * sd
    with np.errstate(divide="ignore", invalid="ignore"):
        width = (up - lo) / mid * 100.0
    return {"mid": mid.to_numpy(), "upper": up.to_numpy(),
            "lower": lo.to_numpy(), "width": width.to_numpy()}


def keltner(high, low, close, n: int = 20, mult: float = 1.5) -> dict[str, np.ndarray]:
    mid = ema(close, n)
    a = atr(high, low, close, n)
    return {"mid": mid, "upper": mid + mult * a, "lower": mid - mult * a}


def squeeze(close, high, low, bb_n=20, bb_k=2.0, kc_n=20, kc_mult=1.5) -> dict:
    bb, kc = bollinger(close, bb_n, bb_k), keltner(high, low, close, kc_n, kc_mult)
    with np.errstate(invalid="ignore"):
        on = (bb["lower"] > kc["lower"]) & (bb["upper"] < kc["upper"])
    on = np.where(np.isfinite(bb["lower"]) & np.isfinite(kc["lower"]), on, False)
    bars = 0
    for v in on[::-1]:
        if bool(v):
            bars += 1
        else:
            break
    return {"on": bool(on[-1]) if on.size else False, "bars": int(bars), "series": on}


def efficiency_ratio(close, n: int = 20) -> np.ndarray:
    """Kaufman ER in [0,1]: net displacement / total path. Trend quality."""
    c = _a(close)
    out = np.full(c.size, np.nan)
    if c.size <= n:
        return out
    change = np.abs(c[n:] - c[:-n])
    d = np.abs(np.diff(c))
    cs = np.concatenate(([0.0], np.cumsum(d)))
    path = cs[n:] - cs[:-n]
    with np.errstate(divide="ignore", invalid="ignore"):
        er = np.where(path > 0, change / path, np.nan)
    out[n:] = np.clip(er, 0.0, 1.0)
    return out


def linreg_slope_r2(close, n: int = 30) -> tuple[float, float]:
    """OLS on log-price. Returns (slope %/bar, R^2). NaN when inadmissible."""
    c = _a(close)[-n:]
    if c.size < n or not np.isfinite(c).all() or np.any(c <= 0):
        return float("nan"), float("nan")
    y = np.log(c)
    x = np.arange(n, dtype=float)
    xm, ym = x.mean(), y.mean()
    sxx = float(((x - xm) ** 2).sum())
    if sxx <= 0:
        return float("nan"), float("nan")
    slope = float(((x - xm) * (y - ym)).sum() / sxx)
    resid = y - (ym + slope * (x - xm))
    ss_tot = float(((y - ym) ** 2).sum())
    r2 = 1.0 - float((resid ** 2).sum()) / ss_tot if ss_tot > 0 else 0.0
    return slope * 100.0, float(np.clip(r2, 0.0, 1.0))


def obv(close, volume) -> np.ndarray:
    c, v = _a(close), _a(volume)
    sign = np.zeros(c.size)
    sign[1:] = np.sign(np.diff(c))
    return np.cumsum(sign * v)


def cmf(high, low, close, volume, n: int = 20) -> np.ndarray:
    h, l, c, v = _a(high), _a(low), _a(close), _a(volume)
    rng = h - l
    safe = np.where(rng > 0, rng, 1.0)
    mfm = np.where(rng > 0, ((c - l) - (h - c)) / safe, 0.0)
    num = pd.Series(mfm * v).rolling(n, min_periods=n).sum().to_numpy()
    den = pd.Series(v).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, num / den, np.nan)


def mfi(high, low, close, volume, n: int = 14) -> np.ndarray:
    h, l, c, v = _a(high), _a(low), _a(close), _a(volume)
    tp = (h + l + c) / 3.0
    rmf = tp * v
    d = np.diff(tp, prepend=tp[0])
    pos = np.where(d > 0, rmf, 0.0)
    neg = np.where(d < 0, rmf, 0.0)
    ps = pd.Series(pos).rolling(n, min_periods=n).sum().to_numpy()
    ns = pd.Series(neg).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100.0 - 100.0 / (1.0 + ps / ns)
    out = np.where((ns == 0) & (ps > 0), 100.0, out)
    out = np.where((ps == 0) & (ns > 0), 0.0, out)
    out = np.where((ps == 0) & (ns == 0), 50.0, out)
    return np.where(np.isfinite(ps) & np.isfinite(ns), out, np.nan)


def rolling_vwap(high, low, close, quote_volume, n: int) -> np.ndarray:
    tp = (_a(high) + _a(low) + _a(close)) / 3.0
    qv = _a(quote_volume)
    num = pd.Series(tp * qv).rolling(n, min_periods=n).sum().to_numpy()
    den = pd.Series(qv).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, num / den, np.nan)


def anchored_vwap(high, low, close, quote_volume, anchor: int) -> dict[str, np.ndarray] | None:
    """Volume-weighted mean and sigma from `anchor` to the end.

    Prices are scaled by the anchor price for numerical stability on 1e-8 assets.
    """
    h, l, c, qv = _a(high), _a(low), _a(close), _a(quote_volume)
    if anchor < 0 or anchor >= c.size:
        return None
    tp = (h + l + c) / 3.0
    p0 = tp[anchor]
    if not np.isfinite(p0) or p0 <= 0:
        return None
    p = tp[anchor:] / p0
    w = qv[anchor:]
    cw = np.cumsum(w)
    if cw.size == 0 or cw[-1] <= 0:
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = np.cumsum(w * p) / cw
        var = np.maximum(0.0, np.cumsum(w * p * p) / cw - mean ** 2)
    sd = np.sqrt(var)
    return {"vwap": mean * p0, "sd": sd * p0,
            "idx": np.arange(anchor, c.size, dtype=np.int64)}


def volume_profile(high, low, quote_volume, bins: int = 48,
                   value_area: float = 0.70) -> dict | None:
    """Uniform intra-bar distribution of quote volume across the bar's range."""
    h, l, qv = _a(high), _a(low), _a(quote_volume)
    if h.size == 0 or bins < 4:
        return None
    lo, hi = float(np.min(l)), float(np.max(h))
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo or lo <= 0:
        return None
    edges = np.linspace(lo, hi, bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    hist = np.zeros(bins)
    for hb, lb, w in zip(h, l, qv):
        if w <= 0 or hb < lb:
            continue
        overlap = np.clip(np.minimum(edges[1:], hb) - np.maximum(edges[:-1], lb), 0.0, None)
        tot = overlap.sum()
        if tot > 0:
            hist += w * overlap / tot
    total = float(hist.sum())
    if total <= 0:
        return None
    poc = int(np.argmax(hist))
    target = total * value_area
    acc = hist[poc]
    i_lo = i_hi = poc
    while acc < target and (i_lo > 0 or i_hi < bins - 1):
        up = hist[i_hi + 1] if i_hi < bins - 1 else -1.0
        dn = hist[i_lo - 1] if i_lo > 0 else -1.0
        if up >= dn:
            i_hi += 1
            acc += up
        else:
            i_lo -= 1
            acc += dn
    return {"poc": float(centers[poc]), "vah": float(edges[i_hi + 1]),
            "val": float(edges[i_lo]), "hist": hist, "edges": edges, "total": total}


def percentile_rank(values, window: int) -> float:
    v = _a(values)[-window:]
    v = v[np.isfinite(v)]
    if v.size < 8:
        return float("nan")
    return float((v <= v[-1]).mean() * 100.0)


def zscore(values, window: int) -> float:
    v = _a(values)[-window:]
    v = v[np.isfinite(v)]
    if v.size < 8:
        return float("nan")
    sd = float(v.std(ddof=0))
    return float((v[-1] - v.mean()) / sd) if sd > 0 else float("nan")


def median_prev(values, window: int) -> float:
    """Median of the `window` observations strictly BEFORE the last one."""
    v = _a(values)
    if v.size < window + 1:
        return float("nan")
    seg = v[-(window + 1):-1]
    seg = seg[np.isfinite(seg)]
    return float(np.median(seg)) if seg.size >= max(3, window // 2) else float("nan")


def beta_alpha(coin_ret: np.ndarray, bench_ret: np.ndarray) -> tuple[float, float]:
    x, y = _a(bench_ret), _a(coin_ret)
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    if x.size < 30:
        return float("nan"), float("nan")
    vx = float(x.var(ddof=0))
    if vx <= 0:
        return float("nan"), float("nan")
    b = float(np.cov(y, x, ddof=0)[0, 1] / vx)
    return b, float(y.mean() - b * x.mean())
