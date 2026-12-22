"""Order-book and taker-flow microstructure.

Correctness fixes:
  * buy impact measured against BEST ASK (not mid) — spread reported separately
  * depth bands anchored to the touch, not to mid
  * partial fills reported explicitly instead of a magic 999 sentinel
  * wall concentration reported (spoofing caveat: resting quotes can be pulled)
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _levels(raw: Any, descending: bool) -> list[tuple[float, float]]:
    out: dict[float, float] = {}
    if not isinstance(raw, list):
        return []
    for row in raw:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        try:
            p, q = float(row[0]), float(row[1])
        except (TypeError, ValueError):
            continue
        if not np.isfinite(p) or not np.isfinite(q) or p <= 0 or q <= 0:
            continue
        out[p] = out.get(p, 0.0) + q
    return sorted(out.items(), key=lambda kv: kv[0], reverse=descending)


def order_book_metrics(raw: dict[str, Any], band_pct: float, probe_notional: float) -> dict[str, Any] | None:
    bids = _levels(raw.get("bids"), True)
    asks = _levels(raw.get("asks"), False)
    if not bids or not asks:
        return None
    best_bid, bid_qty = bids[0]
    best_ask, ask_qty = asks[0]
    if best_ask < best_bid:
        return None  # crossed book: reject, do not guess
    mid = (best_bid + best_ask) / 2.0
    spread_pct = (best_ask - best_bid) / mid * 100.0

    band = band_pct / 100.0
    bid_lo = best_bid * (1.0 - band)
    ask_hi = best_ask * (1.0 + band)
    bid_band = [(p, q) for p, q in bids if p >= bid_lo]
    ask_band = [(p, q) for p, q in asks if p <= ask_hi]
    bid_depth = float(sum(p * q for p, q in bid_band))
    ask_depth = float(sum(p * q for p, q in ask_band))
    total = bid_depth + ask_depth

    # Market-buy probe: fill by notional, partial level fills handled exactly.
    remaining = float(probe_notional)
    cost = base = 0.0
    consumed = 0
    for p, q in asks:
        if remaining <= 1e-9:
            break
        lvl_notional = p * q
        take = min(remaining, lvl_notional)
        cost += take
        base += take / p
        remaining -= take
        consumed += 1
    filled = float(probe_notional) - max(0.0, remaining)
    full_fill = remaining <= 1e-6 and base > 0
    vwap = cost / base if base > 0 else None
    impact_pct = ((vwap / best_ask) - 1.0) * 100.0 if vwap else None       # pure impact
    exec_cost_pct = ((vwap / mid) - 1.0) * 100.0 if vwap else None          # impact + half spread

    bid_wall = max((p * q for p, q in bid_band), default=0.0)
    ask_wall = max((p * q for p, q in ask_band), default=0.0)

    return {
        "best_bid": best_bid,
        "best_ask": best_ask,
        "mid": mid,
        "spread_pct": spread_pct,
        "bid_depth_usd": bid_depth,
        "ask_depth_usd": ask_depth,
        "depth_min_usd": min(bid_depth, ask_depth),
        "imbalance": (bid_depth - ask_depth) / total if total > 0 else None,
        "bid_wall_ratio": bid_wall / bid_depth if bid_depth > 0 else None,
        "ask_wall_ratio": ask_wall / ask_depth if ask_depth > 0 else None,
        "probe_notional_usd": float(probe_notional),
        "filled_notional_usd": filled,
        "full_fill": bool(full_fill),
        "levels_consumed": consumed,
        "buy_vwap": vwap,
        "buy_impact_pct": impact_pct,
        "buy_exec_cost_pct": exec_cost_pct,
        "book_age_ms": (raw.get("_fetched_ms") or 0),
        "band_pct": band_pct,
        "bid_levels_in_band": len(bid_band),
        "ask_levels_in_band": len(ask_band),
    }


def trade_flow_metrics(trades: pd.DataFrame, large_quantile: float,
                       min_coverage_s: int) -> dict[str, Any] | None:
    """Taker flow from aggTrades. buyer_maker=True => seller was the aggressor."""
    if trades is None or trades.empty or len(trades) < 30:
        return None
    n = trades["notional"].to_numpy(dtype=float)
    is_sell = trades["buyer_maker"].to_numpy(dtype=bool)
    ts = trades["ts"].to_numpy(dtype=np.int64)
    coverage = float((ts[-1] - ts[0]) / 1000.0)
    if coverage < min_coverage_s:
        return None

    buy = float(n[~is_sell].sum())
    sell = float(n[is_sell].sum())
    tot = buy + sell
    if tot <= 0:
        return None

    thr = float(np.quantile(n, large_quantile))
    large = n >= thr
    large_buy = float(n[large & ~is_sell].sum())
    large_sell = float(n[large & is_sell].sum())
    large_tot = large_buy + large_sell

    return {
        "trade_count": int(len(n)),
        "coverage_s": coverage,
        "buy_quote_usd": buy,
        "sell_quote_usd": sell,
        "cvd_delta_usd": buy - sell,
        "taker_buy_ratio": buy / tot,
        "large_threshold_usd": thr,
        "large_net_usd": large_buy - large_sell,
        "large_buy_ratio": (large_buy / large_tot) if large_tot > 0 else None,
        "large_share_of_volume": large_tot / tot,
        "median_trade_usd": float(np.median(n)),
    }
