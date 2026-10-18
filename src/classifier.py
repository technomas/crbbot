"""
Symbol state classifier.

Classifies each coin into one of:
- DOWNTREND
- SIDEWAYS
- ACCUMULATION
- EARLY_REVERSAL
- BREAKOUT
- LATE_EXTENSION
- PUMP_RISK
- INSUFFICIENT_DATA
"""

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


def classify_symbol(
    feat: Dict[str, Any],
    regime: MarketRegime,
    settings: Dict[str, Any],
) -> Tuple[SymbolState, List[str]]:
    """Classify symbol state from features."""
    if not feat.get("valid", False):
        return SymbolState.INSUFFICIENT_DATA, ["Insufficient data"]

    strat = settings["strategy"]
    reasons: List[str] = []

    # Unsustainable pump detection.
    if (
        feat["rvol"] > 5.0
        and feat["candle_range_pct"] > 8.0
        and feat["runup_from_support_pct"] > 30.0
    ):
        return SymbolState.PUMP_RISK, ["Sharp unstable pump behavior"]

    # Late extension detection.
    if (
        feat["runup_from_support_pct"] > strat["max_runup_from_support_pct"]
        or feat["distance_from_breakout_atr"] > strat["max_distance_from_breakout_atr"]
    ):
        return SymbolState.LATE_EXTENSION, ["Move already extended"]

    # Breakout detection.
    breakout = (
        feat["close"] > feat["resistance"]
        and feat["rvol"] >= strat["min_rvol_breakout"]
    )

    if breakout and not feat["downtrend_4h"]:
        reasons.append("Closed above resistance with strong volume")
        if feat["relative_strength_72h"] > 0:
            reasons.append("Positive relative strength vs BTC")
        return SymbolState.BREAKOUT, reasons

    # Early reversal detection.
    if (
        feat["close_above_ema20"]
        and feat["higher_low"]
        and feat["rvol"] >= 1.0
        and not feat["downtrend_1h"]
    ):
        reasons.append("Higher low + reclaim of EMA20")
        if feat["close_above_ema20_4h"]:
            reasons.append("4h close above EMA20")
        return SymbolState.EARLY_REVERSAL, reasons

    # Potential accumulation detection.
    if (
        feat["atr_contraction"]
        and feat["range_contraction"]
        and feat["higher_low"]
        and feat["volume_dry_up"]
    ):
        reasons.append("Volatility contraction + higher low + volume dry-up")
        return SymbolState.ACCUMULATION, reasons

    # Sideways without demand.
    if feat["range_contraction"] and not feat["downtrend_1h"]:
        return SymbolState.SIDEWAYS, ["Sideways range"]

    # Default: downtrend continuation.
    return SymbolState.DOWNTREND, ["Downtrend continuation"]