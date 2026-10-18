"""
Signal scoring and decision engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.classifier import SymbolState
from src.regime import MarketRegime


@dataclass
class ScoreBreakdown:
    structure: float = 0.0
    accumulation: float = 0.0
    volume: float = 0.0
    breakout: float = 0.0
    relative_strength: float = 0.0
    liquidity: float = 0.0
    headroom: float = 0.0
    penalties: float = 0.0
    final: float = 0.0


@dataclass
class SignalDecision:
    action: str
    state: str
    symbol: str
    score: Optional[ScoreBreakdown] = None
    reasons: List[str] = field(default_factory=list)
    entry_price: float = 0.0
    invalidation_price: float = 0.0
    targets: Dict[str, float] = field(default_factory=dict)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    """Clamp value between low and high."""
    return max(low, min(high, value))


def _liquidity_score(
    liquidity: Dict[str, float],
    settings: Dict[str, Any],
) -> float:
    """Score liquidity quality."""
    strat = settings["strategy"]

    max_spread = float(strat.get("max_spread_pct_signal", 0.5))
    min_depth = float(strat.get("min_depth_usd", 5000.0))
    max_slippage = float(strat.get("max_est_slippage_pct", 0.35))

    spread = float(liquidity.get("spread_pct", 999.0))
    depth = min(
        float(liquidity.get("bid_depth_1pct_usd", 0.0)),
        float(liquidity.get("ask_depth_1pct_usd", 0.0)),
    )
    slippage = float(liquidity.get("est_slippage_pct", 999.0))

    spread_score = clamp(100.0 - (spread / max_spread) * 100.0) if max_spread > 0 else 0.0
    depth_score = clamp((depth / min_depth) * 100.0) if min_depth > 0 else 0.0
    slippage_score = clamp(100.0 - (slippage / max_slippage) * 100.0) if max_slippage > 0 else 0.0

    return round(0.4 * spread_score + 0.4 * depth_score + 0.2 * slippage_score, 2)


def _build_targets(
    state_name: SymbolState,
    feat: Dict[str, Any],
    settings: Dict[str, Any],
) -> Dict[str, float]:
    """Build structural targets, not arbitrary promises."""
    entry = float(feat["close"])
    atr = float(feat["atr"])
    next_resistance = float(feat["next_resistance"])

    targets: Dict[str, float] = {}

    if next_resistance > entry:
        distance = next_resistance - entry
        targets["structural_1"] = round(entry + distance * 0.5, 8)
        targets["structural_2"] = round(next_resistance, 8)
        targets["structural_3"] = round(entry + distance * 1.5, 8)
    else:
        targets["structural_1"] = round(entry + atr * 2.0, 8)
        targets["structural_2"] = round(entry + atr * 4.0, 8)
        targets["structural_3"] = round(entry + atr * 6.0, 8)

    targets["+15%"] = round(entry * 1.15, 8)
    targets["+30%"] = round(entry * 1.30, 8)
    targets["+50%"] = round(entry * 1.50, 8)

    return targets


def _build_invalidation(
    state_name: SymbolState,
    feat: Dict[str, Any],
    settings: Dict[str, Any],
) -> float:
    """Build invalidation level."""
    entry = float(feat["close"])
    atr = float(feat["atr"])
    atr_mult = float(settings["risk"].get("invalidation_atr_multiplier", 0.5))

    if state_name == SymbolState.BREAKOUT:
        invalidation = float(feat["resistance"]) - atr_mult * atr
    else:
        invalidation = float(feat["support"]) - atr_mult * atr

    if invalidation >= entry:
        invalidation = entry * 0.95

    return round(invalidation, 8)


def evaluate_signal(
    symbol: str,
    state_name: SymbolState,
    feat: Dict[str, Any],
    liquidity: Optional[Dict[str, float]],
    regime: MarketRegime,
    settings: Dict[str, Any],
) -> SignalDecision:
    """Evaluate signal and decide action."""
    strat = settings["strategy"]
    scoring = settings["scoring"]
    weights = scoring["weights"]
    penalties_cfg = scoring["penalties"]

    hard_reasons: List[str] = []

    if not feat.get("valid", False):
        return SignalDecision(
            action="NO_TRADE",
            state=state_name.value,
            symbol=symbol,
            reasons=["Insufficient data"],
        )

    if state_name in (
        SymbolState.PUMP_RISK,
        SymbolState.LATE_EXTENSION,
        SymbolState.INSUFFICIENT_DATA,
    ):
        hard_reasons.append(f"State {state_name.value} is not tradable")

    if regime == MarketRegime.STRONG_BEAR:
        required_rs = float(strat.get("strong_bear_requires_relative_strength", 5.0))
        if feat.get("relative_strength_72h", 0.0) < required_rs:
            hard_reasons.append("Strong bear market and weak relative strength")

    if state_name == SymbolState.BREAKOUT:
        if feat.get("headroom_pct", 0.0) < float(strat.get("min_headroom_pct", 12.0)):
            hard_reasons.append("Not enough headroom to next resistance")

    liquidity_score = 0.0

    if liquidity is not None:
        liquidity_score = _liquidity_score(liquidity, settings)

        if state_name in (SymbolState.BREAKOUT, SymbolState.EARLY_REVERSAL):
            if liquidity.get("spread_pct", 999.0) > float(strat.get("max_spread_pct_signal", 0.5)):
                hard_reasons.append("Spread too high")

            min_depth = min(
                float(liquidity.get("bid_depth_1pct_usd", 0.0)),
                float(liquidity.get("ask_depth_1pct_usd", 0.0)),
            )

            if min_depth < float(strat.get("min_depth_usd", 5000.0)):
                hard_reasons.append("Order book depth too low")

            if liquidity.get("est_slippage_pct", 999.0) > float(strat.get("max_est_slippage_pct", 0.35)):
                hard_reasons.append("Estimated slippage too high")

    elif state_name in (SymbolState.BREAKOUT, SymbolState.EARLY_REVERSAL):
        hard_reasons.append("Missing order book liquidity")

    # Structure score
    structure = 25.0
    if feat.get("uptrend_1h"):
        structure = 80.0
    elif feat.get("close_above_ema50"):
        structure = 65.0
    elif feat.get("close_above_ema20"):
        structure = 55.0
    elif feat.get("higher_low"):
        structure = 45.0

    if feat.get("higher_high"):
        structure += 10.0
    if feat.get("uptrend_4h"):
        structure += 10.0
    if feat.get("downtrend_4h"):
        structure -= 20.0

    structure = clamp(structure)

    # Accumulation score
    accumulation = 20.0
    if feat.get("atr_contraction"):
        accumulation += 25.0
    if feat.get("range_contraction"):
        accumulation += 25.0
    if feat.get("higher_low"):
        accumulation += 20.0
    if feat.get("volume_dry_up"):
        accumulation += 10.0

    accumulation = clamp(accumulation)

    # Volume score
    rvol = float(feat.get("rvol", 0.0))
    if rvol <= 1.0:
        volume_score = 20.0
    else:
        volume_score = clamp(20.0 + (rvol - 1.0) * 40.0)

    # Breakout score
    min_rvol = float(strat.get("min_rvol_breakout", 1.5))

    if state_name == SymbolState.BREAKOUT:
        breakout_score = 60.0 + clamp((rvol - min_rvol) * 25.0, 0.0, 40.0)
    elif feat.get("close", 0.0) > feat.get("resistance", 1e18) * 0.99:
        breakout_score = 35.0
    else:
        breakout_score = 15.0

    breakout_score = clamp(breakout_score)

    # Relative strength score
    rs = float(feat.get("relative_strength_72h", 0.0))
    relative_score = clamp(50.0 + rs * 5.0)

    # Headroom score
    min_headroom = float(strat.get("min_headroom_pct", 12.0))
    headroom_pct = float(feat.get("headroom_pct", 0.0))
    headroom_score = clamp((headroom_pct / (2.0 * min_headroom)) * 100.0) if min_headroom > 0 else 0.0

    # Penalties
    penalties = 0.0

    if state_name == SymbolState.LATE_EXTENSION:
        penalties += float(penalties_cfg.get("late_entry", 15.0))

    if feat.get("runup_from_support_pct", 0.0) > float(strat.get("max_runup_from_support_pct", 25.0)) * 0.8:
        penalties += float(penalties_cfg.get("late_entry", 15.0)) * 0.5

    if regime == MarketRegime.STRONG_BEAR:
        penalties += float(penalties_cfg.get("strong_bear_market", 10.0))

    if liquidity is not None:
        min_depth = min(
            float(liquidity.get("bid_depth_1pct_usd", 0.0)),
            float(liquidity.get("ask_depth_1pct_usd", 0.0)),
        )
        if min_depth < float(strat.get("min_depth_usd", 5000.0)):
            penalties += float(penalties_cfg.get("low_depth", 10.0))

    if headroom_pct < min_headroom:
        penalties += float(penalties_cfg.get("near_resistance", 10.0))

    weighted = (
        float(weights["structure"]) * structure
        + float(weights["accumulation"]) * accumulation
        + float(weights["volume"]) * volume_score
        + float(weights["breakout"]) * breakout_score
        + float(weights["relative_strength"]) * relative_score
        + float(weights["liquidity"]) * liquidity_score
        + float(weights["headroom"]) * headroom_score
    )

    final_score = clamp(weighted - penalties)

    score = ScoreBreakdown(
        structure=round(structure, 2),
        accumulation=round(accumulation, 2),
        volume=round(volume_score, 2),
        breakout=round(breakout_score, 2),
        relative_strength=round(relative_score, 2),
        liquidity=round(liquidity_score, 2),
        headroom=round(headroom_score, 2),
        penalties=round(penalties, 2),
        final=round(final_score, 2),
    )

    if hard_reasons:
        return SignalDecision(
            action="NO_TRADE",
            state=state_name.value,
            symbol=symbol,
            score=score,
            reasons=hard_reasons,
            entry_price=float(feat.get("close", 0.0)),
            invalidation_price=0.0,
            targets={},
        )

    confirmed_threshold = float(scoring.get("confirmed_threshold", 70.0))
    early_threshold = float(scoring.get("early_threshold", 55.0))
    allow_early_setup = bool(strat.get("allow_early_setup", False))

    action = "NO_TRADE"

    if state_name == SymbolState.BREAKOUT and final_score >= confirmed_threshold and liquidity_score >= 60.0:
        action = "CONFIRMED_BREAKOUT"
    elif (
        allow_early_setup
        and state_name in (SymbolState.EARLY_REVERSAL, SymbolState.ACCUMULATION)
        and final_score >= early_threshold
        and liquidity_score >= 50.0
    ):
        action = "EARLY_SETUP"
    elif state_name == SymbolState.ACCUMULATION:
        action = "WATCHLIST"

    targets = _build_targets(state_name, feat, settings)
    invalidation = _build_invalidation(state_name, feat, settings)

    reasons: List[str] = []

    if state_name == SymbolState.BREAKOUT:
        reasons.append("Breakout above resistance")
    if state_name == SymbolState.ACCUMULATION:
        reasons.append("Possible accumulation")
    if state_name == SymbolState.EARLY_REVERSAL:
        reasons.append("Early reversal signs")

    if feat.get("higher_low"):
        reasons.append("Higher low")
    if feat.get("higher_high"):
        reasons.append("Higher high")
    if feat.get("rvol", 0.0) >= min_rvol:
        reasons.append(f"RVOL {feat.get('rvol', 0.0):.2f}")
    if feat.get("relative_strength_72h", 0.0) > 0:
        reasons.append("Positive relative strength vs BTC")

    if not reasons:
        reasons.append("No strong positive evidence")

    return SignalDecision(
        action=action,
        state=state_name.value,
        symbol=symbol,
        score=score,
        reasons=reasons,
        entry_price=float(feat.get("close", 0.0)),
        invalidation_price=invalidation,
        targets=targets,
    )