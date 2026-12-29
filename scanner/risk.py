"""Trade plan construction and net risk/reward calculations.

Plans are analytical scenarios only. The system never submits orders.
"""

from __future__ import annotations

from typing import Any

from scanner.config import Config
from scanner.models import TradePlan


def build_trade_plan(feat: dict[str, Any], cfg: Config, entry: float | None = None) -> TradePlan | None:
    close = float(entry if entry is not None else feat.get("close") or 0.0)
    if close <= 0:
        return None
    atr = feat.get("atr")
    atr = float(atr) if atr is not None and float(atr) > 0 else close * 0.01
    atr = max(atr, close * 1e-6)

    support = feat.get("support")
    support = float(support) if support is not None and float(support) > 0 else None
    buffer_atr = cfg.num("risk.stop_structure_buffer_atr")
    if support is not None and support < close:
        structural_stop = support - buffer_atr * atr
    else:
        structural_stop = close - 1.0 * atr
    raw_distance = max(close - structural_stop, close * 1e-6)
    stop_distance = min(max(raw_distance, cfg.num("risk.stop_atr_min") * atr), cfg.num("risk.stop_atr_max") * atr)
    stop_distance = min(stop_distance, close * 0.5)
    invalidation = close - stop_distance
    risk = close - invalidation
    if risk <= 0 or invalidation <= 0:
        return None

    r1 = cfg.num("risk.tp1_r_multiple")
    r2 = cfg.num("risk.tp2_r_multiple")
    r3 = cfg.num("risk.tp3_r_multiple")
    # Use a real overhead level as TP1 only when it sits in a sensible reward band.
    overhead = []
    for key in ("next_resistance", "resistance"):
        value = feat.get(key)
        if value is not None and float(value) > close + 0.5 * risk:
            overhead.append(float(value))
    tp1_default = close + r1 * risk
    tp1 = tp1_default
    if overhead:
        nearest = min(overhead)
        if nearest <= close + r2 * risk:
            tp1 = nearest
    tp1 = max(tp1, close + 0.5 * risk)
    tp2 = max(close + r2 * risk, tp1 + 0.5 * risk)
    tp3 = max(close + r3 * risk, tp2 + 0.5 * risk)

    fee = cfg.num("risk.fee_pct") / 100.0
    slip = cfg.num("risk.slippage_pct") / 100.0
    # Match the backtest execution model: slippage changes the fill price,
    # then the exchange fee is charged on the resulting notional.
    basis = close * (1.0 + slip) * (1.0 + fee)
    stop_proceeds = invalidation * (1.0 - slip) * (1.0 - fee)
    denominator = basis - stop_proceeds
    if denominator <= 0:
        return None

    def net_rr(target: float) -> float:
        proceeds = target * (1.0 - slip) * (1.0 - fee)
        return float((proceeds - basis) / denominator)

    notes = [
        f"Costs per side: fee {cfg.num('risk.fee_pct'):.3f}% and slippage {cfg.num('risk.slippage_pct'):.3f}%; net RR includes both sides",
        "At least one overhead resistance inside the TP2 band becomes TP1; otherwise TP1 is the configured R multiple",
    ]
    return TradePlan(
        entry=float(close), invalidation=float(invalidation),
        targets={"TP1": float(tp1), "TP2": float(tp2), "TP3": float(tp3)},
        stop_distance=float(stop_distance), risk_per_unit=float(risk),
        rr_gross_tp1=float((tp1 - close) / risk), rr_net_tp1=net_rr(tp1), rr_net_tp2=net_rr(tp2),
        entry_basis=float(basis), notes=notes,
    )
