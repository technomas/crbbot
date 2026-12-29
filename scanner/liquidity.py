"""Order-book microstructure and a conservative historical liquidity proxy.

Order-book data is a snapshot. Resting quotes can be cancelled, so imbalance and
depth are evidence about the current book, not proof of participant intent.
"""

from __future__ import annotations

import time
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
            price, qty = float(row[0]), float(row[1])
        except (TypeError, ValueError):
            continue
        if not np.isfinite(price) or not np.isfinite(qty) or price <= 0 or qty <= 0:
            continue
        out[price] = out.get(price, 0.0) + qty
    return sorted(out.items(), key=lambda kv: kv[0], reverse=descending)


def order_book_metrics(raw: dict[str, Any], band_pct: float = 1.0,
                       probe_notional: float = 1000.0) -> dict[str, Any] | None:
    """Compute spread, band depth, imbalance, and exact market-buy fill impact."""
    bids = _levels(raw.get("bids"), True)
    asks = _levels(raw.get("asks"), False)
    if not bids or not asks:
        return None
    best_bid, _ = bids[0]
    best_ask, _ = asks[0]
    if best_ask < best_bid:
        return None  # crossed book: reject, never guess
    mid = (best_bid + best_ask) / 2.0
    spread_pct = (best_ask - best_bid) / mid * 100.0

    band = band_pct / 100.0
    bid_band = [(p, q) for p, q in bids if p >= best_bid * (1.0 - band)]
    ask_band = [(p, q) for p, q in asks if p <= best_ask * (1.0 + band)]
    bid_depth = float(sum(p * q for p, q in bid_band))
    ask_depth = float(sum(p * q for p, q in ask_band))
    total = bid_depth + ask_depth

    remaining = float(probe_notional)
    cost = base = 0.0
    consumed = 0
    for price, qty in asks:
        if remaining <= 1e-9:
            break
        level_notional = price * qty
        take = min(remaining, level_notional)
        cost += take
        base += take / price
        remaining -= take
        consumed += 1
    filled = float(probe_notional) - max(0.0, remaining)
    full_fill = remaining <= 1e-6 and base > 0
    vwap = cost / base if base > 0 else None
    impact_pct = ((vwap / best_ask) - 1.0) * 100.0 if vwap else None       # pure impact vs best ask
    exec_cost_pct = ((vwap / mid) - 1.0) * 100.0 if vwap else None         # impact + half spread

    bid_wall = max((p * q for p, q in bid_band), default=0.0)
    ask_wall = max((p * q for p, q in ask_band), default=0.0)
    return {
        "source": "orderbook",
        "best_bid": best_bid, "best_ask": best_ask, "mid": mid,
        "spread_pct": spread_pct,
        "bid_depth_usd": bid_depth, "ask_depth_usd": ask_depth,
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
        # Public naming used by the scoring layer.
        "est_slippage_pct": exec_cost_pct if exec_cost_pct is not None else 999.0,
        "bid_ask_imbalance": (bid_depth - ask_depth) / total if total > 0 else 0.0,
        "book_fetched_ms": (raw.get("_fetched_ms") or 0),
        "book_age_ms": max(0, int(time.time() * 1000 - (raw.get("_fetched_ms") or time.time() * 1000))),
        "band_pct": band_pct,
    }


def proxy_liquidity_metrics(df_1h: pd.DataFrame, probe_notional: float = 1000.0) -> dict[str, Any] | None:
    """Historical liquidity proxy from closed 1h candles.

    This is NOT order-book data. It estimates depth from quote volume and a
    high-low range spread proxy. Backtest results inherit this approximation.
    """
    if df_1h is None or len(df_1h) < 24:
        return None
    tail = df_1h.tail(24)
    qv = float(tail["quote_volume"].sum())
    if qv <= 0:
        return None
    # One percent band of a 24h market: assume ~1% of daily quote volume rests
    # within one percent of the touch on each side (explicit modelling assumption).
    depth_min = qv * 0.005
    range_pct = ((tail["high"] - tail["low"]) / tail["close"] * 100.0)
    spread_proxy = float(max(0.02, range_pct.median() / 6.0))
    slip_proxy = float(min(5.0, max(0.02, (probe_notional / max(depth_min, 1.0)) * 100.0 * 0.5)))
    return {
        "source": "proxy",
        "quote_volume_24h_usd": qv,
        "spread_pct": spread_proxy,
        "depth_min_usd": depth_min,
        "bid_depth_usd": depth_min,
        "ask_depth_usd": depth_min,
        "est_slippage_pct": slip_proxy,
        "bid_ask_imbalance": 0.0,
        "imbalance": 0.0,
        "band_pct": 1.0,
    }


def trade_flow_metrics(trades: pd.DataFrame, large_quantile: float = 0.95,
                       min_coverage_s: int = 120) -> dict[str, Any] | None:
    """Taker flow snapshot from aggTrades. buyer_maker=True means seller aggressed."""
    if trades is None or trades.empty or len(trades) < 30:
        return None
    notional = trades["notional"].to_numpy(dtype=float)
    is_sell = trades["buyer_maker"].to_numpy(dtype=bool)
    ts = trades["ts"].to_numpy(dtype=np.int64)
    coverage = float((ts[-1] - ts[0]) / 1000.0)
    if coverage < min_coverage_s:
        return None
    buy = float(notional[~is_sell].sum())
    sell = float(notional[is_sell].sum())
    total = buy + sell
    if total <= 0:
        return None
    threshold = float(np.quantile(notional, large_quantile))
    large = notional >= threshold
    large_buy = float(notional[large & ~is_sell].sum())
    large_sell = float(notional[large & is_sell].sum())
    large_total = large_buy + large_sell
    return {
        "trade_count": int(len(notional)), "coverage_s": coverage,
        "buy_quote_usd": buy, "sell_quote_usd": sell,
        "cvd_delta_usd": buy - sell, "taker_buy_ratio": buy / total,
        "large_threshold_usd": threshold, "large_net_usd": large_buy - large_sell,
        "large_buy_ratio": (large_buy / large_total) if large_total > 0 else None,
        "large_share_of_volume": large_total / total,
        "median_trade_usd": float(np.median(notional)),
    }
