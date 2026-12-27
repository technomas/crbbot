"""Vectorised technical indicators with explicit warm-up and no synthetic fills.

Conventions:
* EMA is SMA-seeded.
* ATR, RSI, and ADX use Wilder's RMA (alpha = 1/n), SMA-seeded.
* Warm-up values stay NaN. Callers must decide how to handle missing values.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _arr(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float64)


def _smooth(a: np.ndarray, n: int, alpha: float) -> np.ndarray:
    out = np.full(a.size, np.nan)
    if n < 1 or a.size < n:
        return out
    finite = np.isfinite(a)
    start = -1
    for i in range(a.size - n + 1):
        if finite[i:i + n].all():
            start = i
            break
    if start < 0:
        return out
    out[start + n - 1] = a[start:start + n].mean()
    for i in range(start + n, a.size):
        out[i] = out[i - 1] + alpha * (a[i] - out[i - 1])
    return out


def ema(x, n: int) -> np.ndarray:
    return _smooth(_arr(x), n, 2.0 / (n + 1.0))


def rma(x, n: int) -> np.ndarray:
    return _smooth(_arr(x), n, 1.0 / n)


def sma(x, n: int) -> np.ndarray:
    return pd.Series(_arr(x)).rolling(n, min_periods=n).mean().to_numpy()


def true_range(high, low, close) -> np.ndarray:
    h, l, c = _arr(high), _arr(low), _arr(close)
    pc = np.empty_like(c)
    pc[0] = np.nan
    pc[1:] = c[:-1]
    return np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)


def atr(high, low, close, n: int = 14) -> np.ndarray:
    return rma(true_range(high, low, close), n)


def rsi(close, n: int = 14) -> np.ndarray:
    c = _arr(close)
    out = np.full(c.size, np.nan)
    if c.size < n + 1:
        return out
    d = np.diff(c)
    gain = np.where(d > 0, d, 0.0)
    loss = np.where(d < 0, -d, 0.0)
    ag, al = rma(gain, n), rma(loss, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        value = 100.0 - 100.0 / (1.0 + ag / al)
    value = np.where((al == 0) & (ag > 0), 100.0, value)
    value = np.where((ag == 0) & (al > 0), 0.0, value)
    value = np.where((ag == 0) & (al == 0), 50.0, value)
    out[1:] = np.where(np.isfinite(ag) & np.isfinite(al), value, np.nan)
    return out


def adx(high, low, close, n: int = 14) -> dict[str, np.ndarray]:
    h, l, c = _arr(high), _arr(low), _arr(close)
    m = h.size
    res = {k: np.full(m, np.nan) for k in ("adx", "plus_di", "minus_di")}
    if m < 2 * n + 1:
        return res
    up = h[1:] - h[:-1]
    down = l[:-1] - l[1:]
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(h, l, c)[1:]
    a, p, q = rma(tr, n), rma(plus_dm, n), rma(minus_dm, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi = 100.0 * p / a
        mdi = 100.0 * q / a
        total = pdi + mdi
        dx = 100.0 * np.abs(pdi - mdi) / total
    dx = np.where(total > 0, dx, 0.0)
    dx = np.where(np.isfinite(pdi) & np.isfinite(mdi), dx, np.nan)
    res["adx"][1:] = rma(dx, n)
    res["plus_di"][1:] = pdi
    res["minus_di"][1:] = mdi
    return res


def bollinger(close, n: int = 20, k: float = 2.0) -> dict[str, np.ndarray]:
    s = pd.Series(_arr(close))
    mid = s.rolling(n, min_periods=n).mean()
    sd = s.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    with np.errstate(divide="ignore", invalid="ignore"):
        width = (upper - lower) / mid * 100.0
    return {"mid": mid.to_numpy(), "upper": upper.to_numpy(),
            "lower": lower.to_numpy(), "width": width.to_numpy()}


def keltner(high, low, close, n: int = 20, mult: float = 1.5) -> dict[str, np.ndarray]:
    mid = ema(close, n)
    a = atr(high, low, close, n)
    return {"mid": mid, "upper": mid + mult * a, "lower": mid - mult * a}


def squeeze(close, high, low, bb_n: int = 20, bb_k: float = 2.0,
            kc_n: int = 20, kc_mult: float = 1.5) -> dict:
    bb = bollinger(close, bb_n, bb_k)
    kc = keltner(high, low, close, kc_n, kc_mult)
    with np.errstate(invalid="ignore"):
        on = (bb["lower"] > kc["lower"]) & (bb["upper"] < kc["upper"])
    on = np.where(np.isfinite(bb["lower"]) & np.isfinite(kc["lower"]), on, False)
    bars = 0
    for value in on[::-1]:
        if bool(value):
            bars += 1
        else:
            break
    return {"on": bool(on[-1]) if on.size else False, "bars": int(bars), "series": on}


def macd(close, fast: int = 12, slow: int = 26, signal: int = 9) -> dict[str, np.ndarray]:
    c = _arr(close)
    line = ema(c, fast) - ema(c, slow)
    sig = ema(line, signal)
    return {"line": line, "signal": sig, "hist": line - sig}


def roc(close, n: int = 12) -> np.ndarray:
    c = _arr(close)
    out = np.full(c.size, np.nan)
    if c.size > n:
        prev = c[:-n]
        with np.errstate(divide="ignore", invalid="ignore"):
            out[n:] = np.where(prev > 0, (c[n:] / prev - 1.0) * 100.0, np.nan)
    return out


def efficiency_ratio(close, n: int = 20) -> np.ndarray:
    c = _arr(close)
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


def linreg_slope_r2(series, n: int = 30) -> tuple[float, float]:
    """OLS on log values over the last n observations. Slope in % per bar."""
    c = _arr(series)[-n:]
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
    c, v = _arr(close), _arr(volume)
    sign = np.zeros(c.size)
    sign[1:] = np.sign(np.diff(c))
    return np.cumsum(sign * v)


def cmf(high, low, close, volume, n: int = 20) -> np.ndarray:
    h, l, c, v = _arr(high), _arr(low), _arr(close), _arr(volume)
    rng = h - l
    safe = np.where(rng > 0, rng, 1.0)
    mfm = np.where(rng > 0, ((c - l) - (h - c)) / safe, 0.0)
    num = pd.Series(mfm * v).rolling(n, min_periods=n).sum().to_numpy()
    den = pd.Series(v).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, num / den, np.nan)


def mfi(high, low, close, volume, n: int = 14) -> np.ndarray:
    h, l, c, v = _arr(high), _arr(low), _arr(close), _arr(volume)
    tp = (h + l + c) / 3.0
    raw_mf = tp * v
    delta = np.diff(tp, prepend=tp[0])
    pos = np.where(delta > 0, raw_mf, 0.0)
    neg = np.where(delta < 0, raw_mf, 0.0)
    ps = pd.Series(pos).rolling(n, min_periods=n).sum().to_numpy()
    ns = pd.Series(neg).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100.0 - 100.0 / (1.0 + ps / ns)
    out = np.where((ns == 0) & (ps > 0), 100.0, out)
    out = np.where((ps == 0) & (ns > 0), 0.0, out)
    out = np.where((ps == 0) & (ns == 0), 50.0, out)
    return np.where(np.isfinite(ps) & np.isfinite(ns), out, np.nan)


def rolling_vwap(high, low, close, quote_volume, n: int) -> np.ndarray:
    tp = (_arr(high) + _arr(low) + _arr(close)) / 3.0
    qv = _arr(quote_volume)
    num = pd.Series(tp * qv).rolling(n, min_periods=n).sum().to_numpy()
    den = pd.Series(qv).rolling(n, min_periods=n).sum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, num / den, np.nan)


def anchored_vwap(high, low, close, quote_volume, anchor: int) -> dict[str, np.ndarray] | None:
    """Volume-weighted mean and sigma from anchor to end, scaled at anchor price."""
    h, l, c, qv = _arr(high), _arr(low), _arr(close), _arr(quote_volume)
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
    return {"vwap": mean * p0, "sd": sd * p0, "idx": np.arange(anchor, c.size)}


def volume_profile(high, low, quote_volume, bins: int = 40,
                   value_area: float = 0.70) -> dict | None:
    """Uniform intra-bar distribution of quote volume across each bar's range."""
    h, l, qv = _arr(high), _arr(low), _arr(quote_volume)
    if h.size == 0 or bins < 4:
        return None
    lo, hi = float(np.min(l)), float(np.max(h))
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo or lo <= 0:
        return None
    edges = np.linspace(lo, hi, bins + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    hist = np.zeros(bins)
    for hb, lb, weight in zip(h, l, qv):
        if weight <= 0 or hb < lb:
            continue
        overlap = np.clip(np.minimum(edges[1:], hb) - np.maximum(edges[:-1], lb), 0.0, None)
        total = overlap.sum()
        if total > 0:
            hist += weight * overlap / total
    total = float(hist.sum())
    if total <= 0:
        return None
    poc = int(np.argmax(hist))
    target = total * value_area
    acc = hist[poc]
    i_lo = i_hi = poc
    while acc < target and (i_lo > 0 or i_hi < bins - 1):
        up = hist[i_hi + 1] if i_hi < bins - 1 else -1.0
        down = hist[i_lo - 1] if i_lo > 0 else -1.0
        if up >= down:
            i_hi += 1
            acc += up
        else:
            i_lo -= 1
            acc += down
    return {"poc": float(centers[poc]), "vah": float(edges[i_hi + 1]),
            "val": float(edges[i_lo]), "hist": hist, "edges": edges, "total": total}


def percentile_rank(values, window: int) -> float:
    v = _arr(values)[-window:]
    v = v[np.isfinite(v)]
    if v.size < 8:
        return float("nan")
    return float((v <= v[-1]).mean() * 100.0)


def zscore(values, window: int) -> float:
    v = _arr(values)[-window:]
    v = v[np.isfinite(v)]
    if v.size < 8:
        return float("nan")
    sd = float(v.std(ddof=0))
    return float((v[-1] - v.mean()) / sd) if sd > 0 else float("nan")


def median_prev(values, window: int) -> float:
    """Median of the `window` observations strictly before the last one."""
    v = _arr(values)
    if v.size < window + 1:
        return float("nan")
    seg = v[-(window + 1):-1]
    seg = seg[np.isfinite(seg)]
    return float(np.median(seg)) if seg.size >= max(3, window // 2) else float("nan")


def beta_alpha(coin_ret: np.ndarray, bench_ret: np.ndarray) -> tuple[float, float]:
    x, y = _arr(bench_ret), _arr(coin_ret)
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    if x.size < 30:
        return float("nan"), float("nan")
    var_x = float(x.var(ddof=0))
    if var_x <= 0:
        return float("nan"), float("nan")
    beta = float(np.cov(y, x, ddof=0)[0, 1] / var_x)
    return beta, float(y.mean() - beta * x.mean())
