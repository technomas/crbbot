"""Swing structure with strict point-in-time confirmation.

A fractal pivot at index i is only KNOWABLE at index i+k. Any consumer must
filter on confirmed_idx <= last_index, otherwise the backtest leaks the future.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Pivot:
    idx: int
    price: float
    kind: str            # "H" | "L"
    confirmed_idx: int


@dataclass(frozen=True)
class Level:
    price: float
    touches: int
    last_idx: int
    strength: float


def find_pivots(high, low, k: int = 3) -> list[Pivot]:
    h, l = np.asarray(high, float), np.asarray(low, float)
    n = h.size
    out: list[Pivot] = []
    for i in range(k, n - k):
        wh, wl = h[i - k:i + k + 1], l[i - k:i + k + 1]
        if h[i] >= wh.max() and h[i] > h[i - 1] and h[i] > h[i + 1]:
            out.append(Pivot(i, float(h[i]), "H", i + k))
        if l[i] <= wl.min() and l[i] < l[i - 1] and l[i] < l[i + 1]:
            out.append(Pivot(i, float(l[i]), "L", i + k))
    out.sort(key=lambda p: (p.idx, p.kind))
    return out


def confirmed(pivots: list[Pivot], last_idx: int) -> list[Pivot]:
    return [p for p in pivots if p.confirmed_idx <= last_idx]


def structure_state(pivots: list[Pivot], close: float) -> dict:
    highs = [p for p in pivots if p.kind == "H"][-3:]
    lows = [p for p in pivots if p.kind == "L"][-3:]
    hh = len(highs) >= 2 and highs[-1].price > highs[-2].price
    hl = len(lows) >= 2 and lows[-1].price > lows[-2].price
    lh = len(highs) >= 2 and highs[-1].price < highs[-2].price
    ll = len(lows) >= 2 and lows[-1].price < lows[-2].price
    trend = "UP" if (hh and hl) else ("DOWN" if (lh and ll) else "RANGE")
    sh = highs[-1] if highs else None
    sl = lows[-1] if lows else None
    return {
        "trend": trend, "hh": bool(hh), "hl": bool(hl), "lh": bool(lh), "ll": bool(ll),
        "swing_high": sh.price if sh else None,
        "swing_high_idx": sh.idx if sh else None,
        "swing_low": sl.price if sl else None,
        "swing_low_idx": sl.idx if sl else None,
        "bos_up": bool(sh is not None and close > sh.price),
        "choch_up": bool(trend == "DOWN" and sh is not None and close > sh.price),
        "n_swing_highs": len(highs), "n_swing_lows": len(lows),
    }


def cluster_levels(pivots: list[Pivot], atr: float, tol_atr: float,
                   kind: str, n_bars: int, decay: float = 60.0) -> list[Level]:
    pts = sorted([p for p in pivots if p.kind == kind], key=lambda p: p.price)
    if not pts or not np.isfinite(atr) or atr <= 0:
        return []
    tol = tol_atr * atr
    groups: list[list[Pivot]] = []
    for p in pts:
        if groups:
            anchor = float(np.mean([q.price for q in groups[-1]]))
            if p.price - anchor <= tol:
                groups[-1].append(p)
                continue
        groups.append([p])
    out: list[Level] = []
    for g in groups:
        last = max(q.idx for q in g)
        recency = float(np.exp(-(n_bars - 1 - last) / decay))
        out.append(Level(
            price=float(np.mean([q.price for q in g])),
            touches=len(g), last_idx=last,
            strength=float(len(g) * (0.4 + 0.6 * recency)),
        ))
    out.sort(key=lambda lv: lv.price)
    return out


def pick_resistance(levels: list[Level], close: float, min_touches: int = 1) -> Level | None:
    cand = [lv for lv in levels if lv.price > close and lv.touches >= min_touches]
    return min(cand, key=lambda lv: lv.price) if cand else None


def pick_support(levels: list[Level], close: float, min_touches: int = 1) -> Level | None:
    cand = [lv for lv in levels if lv.price < close and lv.touches >= min_touches]
    return max(cand, key=lambda lv: lv.price) if cand else None


def next_resistance(levels: list[Level], ref: float, min_touches: int = 1) -> Level | None:
    cand = [lv for lv in levels if lv.price > ref and lv.touches >= min_touches]
    return min(cand, key=lambda lv: lv.price) if cand else None


def detect_sweep(high, low, close, level: float, atr: float,
                 lookback: int, rvol: np.ndarray | None = None,
                 min_rvol: float = 1.2) -> dict | None:
    """Liquidity sweep / Wyckoff spring: pierce a level then close back above it."""
    h, l, c = np.asarray(high, float), np.asarray(low, float), np.asarray(close, float)
    n = c.size
    if not np.isfinite(atr) or atr <= 0 or not np.isfinite(level) or level <= 0:
        return None
    for i in range(max(0, n - lookback), n):
        if l[i] >= level - 0.02 * atr or c[i] <= level:
            continue
        if rvol is not None and np.isfinite(rvol[i]) and rvol[i] < min_rvol:
            continue
        if i + 1 < n and np.min(c[i + 1:]) < level * 0.995:
            continue  # reclaim failed
        return {"idx": int(i), "bars_ago": int(n - 1 - i),
                "depth_atr": float((level - l[i]) / atr),
                "close_location": float((c[i] - l[i]) / (h[i] - l[i])) if h[i] > l[i] else 0.5}
    return None


def pullback_depths(pivots: list[Pivot]) -> list[float]:
    """Successive H->L correction depths (%) — the VCP contraction sequence."""
    seq = sorted(pivots, key=lambda p: p.idx)
    out: list[float] = []
    last_high: Pivot | None = None
    for p in seq:
        if p.kind == "H":
            last_high = p
        elif p.kind == "L" and last_high is not None and last_high.price > 0 and p.idx > last_high.idx:
            out.append((last_high.price - p.price) / last_high.price * 100.0)
            last_high = None
    return out
