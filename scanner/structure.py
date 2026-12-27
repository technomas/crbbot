"""Point-in-time market structure: pivots, BOS, CHoCH, levels, sweeps, zones."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Pivot:
    idx: int
    price: float
    kind: str            # "H" or "L"
    confirmed_idx: int


@dataclass(frozen=True)
class Level:
    price: float
    touches: int
    last_idx: int
    strength: float


def find_pivots(high, low, k: int = 3) -> list[Pivot]:
    """Fractal pivots. A pivot at i is only confirmed at i + k."""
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
    """Classify recent swing structure using confirmed pivots only.

    BOS: close breaks the most recent confirmed swing high/low in trend direction.
    CHoCH: first break against the prior structure (down->up or up->down).
    """
    highs = [p for p in pivots if p.kind == "H"][-3:]
    lows = [p for p in pivots if p.kind == "L"][-3:]
    hh = len(highs) >= 2 and highs[-1].price > highs[-2].price
    hl = len(lows) >= 2 and lows[-1].price > lows[-2].price
    lh = len(highs) >= 2 and highs[-1].price < highs[-2].price
    ll = len(lows) >= 2 and lows[-1].price < lows[-2].price
    trend = "UP" if (hh and hl) else ("DOWN" if (lh and ll) else "RANGE")
    swing_high = highs[-1] if highs else None
    swing_low = lows[-1] if lows else None
    bos_up = bool(swing_high is not None and close > swing_high.price)
    bos_down = bool(swing_low is not None and close < swing_low.price)
    # CHoCH is judged against the structure observed before the break.
    choch_up = bool(bos_up and (lh or ll or trend == "DOWN"))
    choch_down = bool(bos_down and (hh or hl or trend == "UP"))
    return {
        "trend": trend, "hh": bool(hh), "hl": bool(hl), "lh": bool(lh), "ll": bool(ll),
        "swing_high": swing_high.price if swing_high else None,
        "swing_high_idx": swing_high.idx if swing_high else None,
        "swing_low": swing_low.price if swing_low else None,
        "swing_low_idx": swing_low.idx if swing_low else None,
        "bos_up": bos_up, "bos_down": bos_down,
        "choch_up": choch_up, "choch_down": choch_down,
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
    for group in groups:
        last = max(q.idx for q in group)
        recency = float(np.exp(-(n_bars - 1 - last) / decay))
        out.append(Level(
            price=float(np.mean([q.price for q in group])),
            touches=len(group), last_idx=last,
            strength=float(len(group) * (0.4 + 0.6 * recency)),
        ))
    out.sort(key=lambda level: level.price)
    return out


def pick_resistance(levels: list[Level], close: float) -> Level | None:
    cand = [level for level in levels if level.price > close]
    return min(cand, key=lambda level: level.price) if cand else None


def pick_support(levels: list[Level], close: float) -> Level | None:
    cand = [level for level in levels if level.price < close]
    return max(cand, key=lambda level: level.price) if cand else None


def next_resistance(levels: list[Level], ref: float) -> Level | None:
    cand = [level for level in levels if level.price > ref * 1.0001]
    return min(cand, key=lambda level: level.price) if cand else None


def detect_sweep(high, low, close, level: float, atr: float,
                 lookback: int, rvol: np.ndarray | None = None,
                 min_rvol: float = 1.2) -> dict | None:
    """Liquidity sweep / spring: pierce a support level, then close back above it."""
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
            continue
        return {"idx": int(i), "bars_ago": int(n - 1 - i),
                "depth_atr": float((level - l[i]) / atr),
                "close_location": float((c[i] - l[i]) / (h[i] - l[i])) if h[i] > l[i] else 0.5}
    return None


def pullback_depths(pivots: list[Pivot]) -> list[float]:
    """Successive H->L correction depths in percent (VCP contraction sequence)."""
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


def zones_around(level: Level | None, atr: float, kind: str, n_bars: int) -> dict | None:
    """Approximate supply/demand zone around a clustered swing level."""
    if level is None or not np.isfinite(atr) or atr <= 0:
        return None
    if kind == "supply":
        low, high = level.price - 0.10 * atr, level.price + 0.35 * atr
    else:
        low, high = level.price - 0.35 * atr, level.price + 0.10 * atr
    return {"low": float(low), "high": float(high), "touches": level.touches,
            "last_idx": level.last_idx, "bars_ago": int(max(0, n_bars - 1 - level.last_idx))}
