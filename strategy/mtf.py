"""
Professional Crypto Bot - Unified Multi-Timeframe Analyzer v2

Single source of truth for MTF:
1W -> 1D -> 4H -> 1H -> 15M
All inputs must contain CLOSED candles only.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict, List, Any, Optional
import math

from indicators.market_structure import analyze_market_structure


@dataclass
class TimeframeAnalysis:
    timeframe: str
    trend: str
    structure: str
    bos_up: bool
    bos_down: bool
    sweep_low: bool
    sweep_high: bool
    last_swing_high: Optional[float]
    last_swing_low: Optional[float]

    def to_dict(self):
        return asdict(self)


@dataclass
class MTFAnalysisResult:
    aligned_bullish: bool
    aligned_bearish: bool
    bullish_count: int
    bearish_count: int
    neutral_count: int
    confidence: float
    analyses: Dict[str, TimeframeAnalysis]

    def to_dict(self):
        return {
            "aligned_bullish": self.aligned_bullish,
            "aligned_bearish": self.aligned_bearish,
            "bullish_count": self.bullish_count,
            "bearish_count": self.bearish_count,
            "neutral_count": self.neutral_count,
            "confidence": self.confidence,
            "analyses": {k: v.to_dict() for k, v in self.analyses.items()},
        }


def _structure_label(r) -> str:
    if r.bos_up:
        return "BOS_UP"
    if r.bos_down:
        return "BOS_DOWN"
    if r.sweep_low:
        return "SWEEP_LOW"
    if r.sweep_high:
        return "SWEEP_HIGH"
    return "STRUCTURE"


def _normalize_ohlcv(data: Any) -> Optional[Dict[str, List[float]]]:
    if not isinstance(data, dict):
        return None
    keys = ("highs", "lows", "closes")
    if not all(k in data for k in keys):
        # Support common OHLCV naming.
        if all(k in data for k in ("high", "low", "close")):
            data = {
                "highs": data["high"],
                "lows": data["low"],
                "closes": data["close"],
                "volumes": data.get("volume", data.get("volumes")),
            }
        else:
            return None

    out = {k: list(data.get(k, [])) for k in ("highs", "lows", "closes")}
    out["volumes"] = list(data.get("volumes", [])) if data.get("volumes") is not None else []
    n = min(len(out["highs"]), len(out["lows"]), len(out["closes"]))
    if n < 30:
        return None
    for k in ("highs", "lows", "closes"):
        out[k] = [float(x) for x in out[k][-n:]]
    if out["volumes"]:
        out["volumes"] = [float(x) for x in out["volumes"][-n:]]
    return out


def analyze_multi_timeframe(
    candles_by_tf: Dict[str, Dict[str, List[float]]],
    timeframes: Optional[List[str]] = None,
) -> MTFAnalysisResult:
    """
    Analyze every requested timeframe once.

    Weighting:
      1W  = 3
      1D  = 3
      4H  = 3
      1H  = 2
      15M = 1

    Higher TFs have more influence. A single lower-TF signal cannot overturn
    a strong higher-TF conflict.
    """
    if timeframes is None:
        timeframes = ["1W", "1D", "4H", "1H", "15M"]

    weights = {"1W": 3, "1D": 3, "4H": 3, "1H": 2, "15M": 1}
    analyses: Dict[str, TimeframeAnalysis] = {}

    bull_weight = 0
    bear_weight = 0

    for tf in timeframes:
        raw = _normalize_ohlcv(candles_by_tf.get(tf))
        if raw is None:
            continue

        r = analyze_market_structure(
            raw["highs"], raw["lows"], raw["closes"], raw["volumes"] or None
        )

        structure = _structure_label(r)
        analyses[tf] = TimeframeAnalysis(
            timeframe=tf,
            trend=r.trend,
            structure=structure,
            bos_up=r.bos_up,
            bos_down=r.bos_down,
            sweep_low=r.sweep_low,
            sweep_high=r.sweep_high,
            last_swing_high=r.last_swing_high,
            last_swing_low=r.last_swing_low,
        )

        w = weights.get(tf, 1)
        if r.trend == "BULLISH":
            bull_weight += w
        elif r.trend == "BEARISH":
            bear_weight += w

    # Adaptive alignment: optional higher timeframes must not make a new
    # listing impossible to qualify simply because those candles do not yet
    # exist. The mandatory production profile is 4H + 1H + 15M. For a full
    # profile this preserves the original 8-weight threshold; for a partial
    # profile it requires at least 60% of the available directional weight
    # and a minimum bullish/bearish weight of 4.
    total_available_weight = sum(weights.get(tf, 1) for tf in analyses)
    directional_total = bull_weight + bear_weight
    adaptive_threshold = max(4, math.ceil(total_available_weight * 0.60))
    if total_available_weight >= 12:
        adaptive_threshold = 8

    total = directional_total
    confidence = abs(bull_weight - bear_weight) / total if total else 0.0

    return MTFAnalysisResult(
        aligned_bullish=(bull_weight >= adaptive_threshold and bull_weight > bear_weight),
        aligned_bearish=(bear_weight >= adaptive_threshold and bear_weight > bull_weight),
        bullish_count=sum(x.trend == "BULLISH" for x in analyses.values()),
        bearish_count=sum(x.trend == "BEARISH" for x in analyses.values()),
        neutral_count=sum(x.trend == "NEUTRAL" for x in analyses.values()),
        confidence=round(min(confidence, 1.0), 4),
        analyses=analyses,
    )


# Backward-compatible class name for callers that already instantiate it.
class MultiTimeframeAnalyzer:
    def analyze(self, candles_by_tf, timeframes=None):
        return analyze_multi_timeframe(candles_by_tf, timeframes)

    def analyze_multi_timeframe(self, candles_by_tf, timeframes=None):
        return analyze_multi_timeframe(candles_by_tf, timeframes)
