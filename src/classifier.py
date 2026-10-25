"""Transparent setup-state classification; a state is not a trade recommendation by itself."""
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Tuple
from src.regime import MarketRegime

class SymbolState(str, Enum):
    DOWNTREND = "DOWNTREND"
    SIDEWAYS = "SIDEWAYS"
    ACCUMULATION = "ACCUMULATION"
    EARLY_REVERSAL = "EARLY_REVERSAL"
    BREAKOUT = "BREAKOUT"
    LATE_EXTENSION = "LATE_EXTENSION"
    PUMP_RISK = "PUMP_RISK"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


def classify_symbol(feat: Dict[str, Any], regime: MarketRegime, settings: Dict[str, Any]) -> Tuple[SymbolState, List[str]]:
    if not feat.get("valid", False):
        return SymbolState.INSUFFICIENT_DATA, ["Insufficient or invalid candle data"]
    strat = settings.get("strategy", {})
    reasons: List[str] = []
    if (feat.get("rvol", 0) >= 4 and feat.get("candle_range_pct", 0) >= 8
            and feat.get("runup_from_support_pct", 0) >= 25):
        return SymbolState.PUMP_RISK, ["Extreme volume/range/run-up: chase risk"]
    if (feat.get("runup_from_support_pct", 0) > float(strat.get("max_runup_from_support_pct", 35))
            or feat.get("distance_from_breakout_atr", 0) > float(strat.get("max_distance_from_breakout_atr", 2.5))):
        return SymbolState.LATE_EXTENSION, ["Price is extended; avoid chasing"]

    breakout = (
        feat.get("close", 0) > feat.get("resistance", float("inf"))
        and feat.get("rvol", 0) >= float(strat.get("min_rvol_breakout", 1.4))
        and feat.get("close_location", 0.5) >= float(strat.get("min_breakout_close_location", 0.60))
    )
    if breakout:
        reasons.append("Closed above prior resistance with elevated relative volume")
        if feat.get("relative_strength_72h", 0) > 0:
            reasons.append("Outperforming BTC over the comparison window")
        return SymbolState.BREAKOUT, reasons

    # A higher-low/reclaim setup is allowed while the broader trend is still weak;
    # that is precisely why this scanner watches transitions, not only established uptrends.
    reclaim = (
        feat.get("close_above_ema20") and feat.get("higher_low")
        and feat.get("close_location", 0.5) >= float(strat.get("min_reversal_close_location", 0.55))
        and (feat.get("rvol", 0) >= 0.65 or feat.get("higher_high"))
    )
    if reclaim:
        reasons.append("Higher-low structure with EMA20 reclaim / stabilization")
        if feat.get("close_above_ema20_4h"):
            reasons.append("4h close is above EMA20")
        return SymbolState.EARLY_REVERSAL, reasons

    accumulation = (
        (feat.get("atr_contraction") or feat.get("range_contraction"))
        and feat.get("higher_low")
        and (feat.get("volume_dry_up") or feat.get("rvol", 0) < 0.9)
        and feat.get("runup_from_support_pct", 0) <= float(strat.get("max_runup_from_support_pct", 35))
        and feat.get("close_location", 0.5) >= float(strat.get("min_base_close_location", 0.45))
        and (feat.get("no_recent_lower_low", True) or feat.get("absorption_proxy", False))
    )
    if accumulation:
        reasons.append("Potential base: higher low + volatility/range contraction + reduced selling activity")
        if feat.get("relative_strength_72h", 0) > 0:
            reasons.append("Relative strength vs BTC is positive")
        return SymbolState.ACCUMULATION, reasons

    if feat.get("range_contraction") and not feat.get("downtrend_1h"):
        return SymbolState.SIDEWAYS, ["Tight range without enough reversal confirmation"]
    return SymbolState.DOWNTREND, ["No qualifying transition setup"]
