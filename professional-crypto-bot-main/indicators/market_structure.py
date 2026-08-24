"""
Professional Crypto Bot - Market Structure Engine v2

Goals:
- No lookahead: pivots are confirmed only after `right` bars.
- BOS is based on CLOSED candles breaking a confirmed swing.
- Liquidity sweep requires wick-through + close-back-through.
- Structure state is deterministic and serializable.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any
import math


@dataclass(frozen=True)
class SwingPoint:
    index: int
    price: float
    kind: str  # "high" / "low"
    strength: int


@dataclass(frozen=True)
class StructureEvent:
    event: str  # BOS_UP, BOS_DOWN, SWEEP_LOW, SWEEP_HIGH
    index: int
    level: float
    close: float
    confidence: float
    confirmed: bool = True


@dataclass
class MarketStructureResult:
    trend: str = "NEUTRAL"  # BULLISH / BEARISH / NEUTRAL
    last_swing_high: Optional[float] = None
    last_swing_low: Optional[float] = None
    previous_swing_high: Optional[float] = None
    previous_swing_low: Optional[float] = None
    higher_high: bool = False
    higher_low: bool = False
    lower_high: bool = False
    lower_low: bool = False
    bos_up: bool = False
    bos_down: bool = False
    sweep_low: bool = False
    sweep_high: bool = False
    events: List[StructureEvent] = None

    def __post_init__(self):
        if self.events is None:
            self.events = []

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["events"] = [asdict(x) for x in self.events]
        return d


def _valid_numbers(*values: float) -> bool:
    return all(v is not None and math.isfinite(float(v)) for v in values)


def detect_confirmed_pivots(
    highs: List[float],
    lows: List[float],
    left: int = 3,
    right: int = 3,
) -> List[SwingPoint]:
    """
    Detect confirmed pivots.

    A pivot at i is confirmed only when bars i+1..i+right exist.
    Therefore the last `right` candles can never create a confirmed pivot.
    """
    n = min(len(highs), len(lows))
    if n < left + right + 1:
        return []

    pivots: List[SwingPoint] = []

    for i in range(left, n - right):
        h = float(highs[i])
        l = float(lows[i])

        left_highs = [float(x) for x in highs[i-left:i]]
        right_highs = [float(x) for x in highs[i+1:i+right+1]]
        left_lows = [float(x) for x in lows[i-left:i]]
        right_lows = [float(x) for x in lows[i+1:i+right+1]]

        if _valid_numbers(h, l) and h > max(left_highs) and h >= max(right_highs):
            strength = sum(h >= x for x in left_highs + right_highs)
            pivots.append(SwingPoint(i, h, "high", strength))

        if _valid_numbers(h, l) and l < min(left_lows) and l <= min(right_lows):
            strength = sum(l <= x for x in left_lows + right_lows)
            pivots.append(SwingPoint(i, l, "low", strength))

    pivots.sort(key=lambda x: x.index)
    return pivots


def analyze_market_structure(
    highs: List[float],
    lows: List[float],
    closes: List[float],
    volumes: Optional[List[float]] = None,
    left: int = 3,
    right: int = 3,
    volume_multiplier: float = 1.20,
) -> MarketStructureResult:
    """
    Analyze structure using only confirmed swings and CLOSED candles.

    BOS:
      - bullish: latest closed candle closes above latest confirmed swing high
      - bearish: latest closed candle closes below latest confirmed swing low

    Sweep:
      - low sweep: candle low pierces confirmed swing low but closes back above it
      - high sweep: candle high pierces confirmed swing high but closes back below it
    """
    result = MarketStructureResult()

    n = min(len(highs), len(lows), len(closes))
    if n < left + right + 5:
        return result

    # Ignore an incomplete last candle if the caller already supplied one by
    # convention; this engine treats the final supplied candle as closed.
    h = [float(x) for x in highs[:n]]
    l = [float(x) for x in lows[:n]]
    c = [float(x) for x in closes[:n]]
    v = [float(x) for x in volumes[:n]] if volumes and len(volumes) >= n else None

    pivots = detect_confirmed_pivots(h, l, left, right)
    highs_p = [p for p in pivots if p.kind == "high"]
    lows_p = [p for p in pivots if p.kind == "low"]

    if highs_p:
        result.last_swing_high = highs_p[-1].price
        if len(highs_p) >= 2:
            result.previous_swing_high = highs_p[-2].price
            result.higher_high = highs_p[-1].price > highs_p[-2].price
            result.lower_high = highs_p[-1].price < highs_p[-2].price

    if lows_p:
        result.last_swing_low = lows_p[-1].price
        if len(lows_p) >= 2:
            result.previous_swing_low = lows_p[-2].price
            result.higher_low = lows_p[-1].price > lows_p[-2].price
            result.lower_low = lows_p[-1].price < lows_p[-2].price

    # Trend from the latest pair of structural comparisons.
    bull_votes = int(result.higher_high) + int(result.higher_low)
    bear_votes = int(result.lower_high) + int(result.lower_low)
    if bull_votes >= 2:
        result.trend = "BULLISH"
    elif bear_votes >= 2:
        result.trend = "BEARISH"

    close = c[-1]
    high = h[-1]
    low = l[-1]

    # Volume confirmation is optional. It increases event confidence but never
    # creates an event by itself.
    vol_ok = True
    if v is not None and len(v) >= 21:
        avg_vol = sum(v[-21:-1]) / 20.0
        vol_ok = avg_vol <= 0 or v[-1] >= avg_vol * volume_multiplier

    if result.last_swing_high is not None and close > result.last_swing_high:
        result.bos_up = True
        conf = 0.75 + (0.15 if vol_ok else 0.0)
        result.events.append(
            StructureEvent("BOS_UP", n - 1, result.last_swing_high, close, min(conf, 1.0))
        )

    if result.last_swing_low is not None and close < result.last_swing_low:
        result.bos_down = True
        conf = 0.75 + (0.15 if vol_ok else 0.0)
        result.events.append(
            StructureEvent("BOS_DOWN", n - 1, result.last_swing_low, close, min(conf, 1.0))
        )

    # Sweep low/high: pierce + reclaim. Do not call a sweep a rejection unless
    # the candle closes back through the level.
    if result.last_swing_low is not None:
        level = result.last_swing_low
        if low < level and close > level:
            result.sweep_low = True
            result.events.append(
                StructureEvent("SWEEP_LOW", n - 1, level, close, 0.85 if vol_ok else 0.70)
            )

    if result.last_swing_high is not None:
        level = result.last_swing_high
        if high > level and close < level:
            result.sweep_high = True
            result.events.append(
                StructureEvent("SWEEP_HIGH", n - 1, level, close, 0.85 if vol_ok else 0.70)
            )

    return result
