"""
MTF gating rules.

This module intentionally does not calculate indicators. It only converts the
unified MTF result into deterministic approval/penalty signals.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class MTFGate:
    allowed: bool
    direction: str
    score_adjustment: float
    reason: str


def evaluate_mtf_gate(mtf_result: Any, direction: str = "LONG") -> MTFGate:
    direction = direction.upper()

    if direction == "LONG":
        if getattr(mtf_result, "aligned_bullish", False):
            return MTFGate(True, "LONG", 6.0, "Higher-timeframe bullish alignment")
        if getattr(mtf_result, "aligned_bearish", False):
            return MTFGate(False, "LONG", -10.0, "Higher-timeframe bearish conflict")
        return MTFGate(False, "LONG", -4.0, "Insufficient bullish MTF alignment")

    if direction == "SHORT":
        if getattr(mtf_result, "aligned_bearish", False):
            return MTFGate(True, "SHORT", 6.0, "Higher-timeframe bearish alignment")
        if getattr(mtf_result, "aligned_bullish", False):
            return MTFGate(False, "SHORT", -10.0, "Higher-timeframe bullish conflict")
        return MTFGate(False, "SHORT", -4.0, "Insufficient bearish MTF alignment")

    return MTFGate(False, direction, -10.0, "Unsupported direction")
