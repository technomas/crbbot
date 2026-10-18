"""Setup-state classification for decline-to-reversal and breakout pathways."""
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
    """Classify only supported states; classification alone does not authorize a signal."""
    if not feat.get("valid", False):
        return SymbolState.INSUFFICIENT_DATA, [str(feat.get("invalid_reason", "Insufficient or invalid candle data"))]

    strat = settings.get("strategy", {})
    rvol = float(feat.get("rvol", 0.0) or 0.0)
    runup = float(feat.get("runup_from_support_pct", 0.0) or 0.0)
    drawdown = float(feat.get("drawdown_from_lookback_high_pct", 0.0) or 0.0)
    min_drawdown = float(strat.get("min_drawdown_from_high_pct", 12.0))
    max_runup = float(strat.get("max_runup_from_support_pct", 35.0))
    max_breakout_atr = float(strat.get("max_distance_from_breakout_atr", 2.5))

    if rvol >= 4 and float(feat.get("candle_range_pct", 0.0) or 0.0) >= 8 and runup >= 25:
        return SymbolState.PUMP_RISK, ["Extreme relative volume/range/run-up: chase risk"]

    if runup > max_runup or float(feat.get("distance_from_breakout_atr", 0.0) or 0.0) > max_breakout_atr:
        return SymbolState.LATE_EXTENSION, ["Price is extended from the recent base/breakout; avoid chasing"]

    resistance = float(feat.get("resistance", float("inf")) or float("inf"))
    close = float(feat.get("close", 0.0) or 0.0)
    breakout = close > resistance and rvol >= float(strat.get("min_rvol_breakout", 1.4))
    if breakout:
        reasons = ["Closed above the prior-range high with elevated relative volume"]
        if feat.get("relative_strength_valid") and float(feat.get("relative_strength_72h", 0.0) or 0.0) > 0:
            reasons.append("Outperforming BTC over the matched 72-hour window")
        elif not feat.get("relative_strength_valid"):
            reasons.append("Relative-strength reference unavailable; score is conservative")
        return SymbolState.BREAKOUT, reasons

    # A large enough prior decline is part of the intended early-reversal thesis.
    # Trend being bearish is not itself a veto; a constructive structure may be a setup.
    decline_sufficient = drawdown >= min_drawdown
    reclaim = (
        decline_sufficient
        and bool(feat.get("close_above_ema20"))
        and bool(feat.get("higher_low"))
        and (rvol >= float(strat.get("min_rvol_early", 0.65)) or bool(feat.get("higher_high")))
    )
    if reclaim:
        reasons = [f"Early reversal: higher-low and EMA20 reclaim after {drawdown:.1f}% drawdown from the prior-range high"]
        if feat.get("close_above_ema20_4h"):
            reasons.append("4h close is above EMA20")
        if regime in (MarketRegime.BEAR, MarketRegime.STRONG_BEAR):
            reasons.append(f"Broader BTC regime is {regime.value}; failure risk is elevated")
        return SymbolState.EARLY_REVERSAL, reasons

    accumulation = (
        decline_sufficient
        and bool(feat.get("higher_low"))
        and (bool(feat.get("atr_contraction")) or bool(feat.get("range_contraction")))
        and (bool(feat.get("volume_dry_up")) or rvol < 0.9)
        and runup <= max_runup
    )
    if accumulation:
        reasons = [f"Potential base after {drawdown:.1f}% drawdown: higher-low plus contraction/reduced selling activity"]
        if feat.get("relative_strength_valid") and float(feat.get("relative_strength_72h", 0.0) or 0.0) > 0:
            reasons.append("Relative strength vs BTC is positive")
        return SymbolState.ACCUMULATION, reasons

    if drawdown < min_drawdown:
        detail = f"Prior-range drawdown {drawdown:.1f}% is below the {min_drawdown:.1f}% minimum for an early-transition setup"
        if feat.get("range_contraction") and not feat.get("downtrend_1h"):
            return SymbolState.SIDEWAYS, [detail, "Tight range without enough decline/reversal confirmation"]
        return SymbolState.DOWNTREND, [detail, "No qualified transition structure yet"]

    if feat.get("range_contraction") and not feat.get("downtrend_1h"):
        return SymbolState.SIDEWAYS, ["Tight range without enough reversal confirmation"]
    return SymbolState.DOWNTREND, ["No confirmed higher-low/reclaim or base conditions"]
