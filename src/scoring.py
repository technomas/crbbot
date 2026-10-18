"""Rule-gated ranking and signal decisions. Scores are heuristics, never probabilities."""
from __future__ import annotations

import math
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


def clamp(v: float, low: float = 0.0, high: float = 100.0) -> float:
    if not math.isfinite(float(v)):
        return low
    return max(low, min(high, float(v)))


def _finite_float(value: Any, default: float) -> float:
    try:
        parsed = float(value)
        return parsed if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def _liquidity_score(liq: Optional[Dict[str, float]], settings: Dict[str, Any]) -> float:
    strat = settings.get("strategy", {})
    if not liq:
        return clamp(float(strat.get("unknown_liquidity_score", 35.0)))
    max_spread = max(0.01, float(strat.get("max_spread_pct_signal", 0.6)))
    min_depth = max(1.0, float(strat.get("min_depth_usd", 3000)))
    max_slippage = max(0.01, float(strat.get("max_est_slippage_pct", 0.5)))
    spread = max(0.0, _finite_float(liq.get("spread_pct"), 999.0))
    depth = min(_finite_float(liq.get("bid_depth_1pct_usd"), 0.0), _finite_float(liq.get("ask_depth_1pct_usd"), 0.0))
    slippage = max(0.0, _finite_float(liq.get("est_slippage_pct"), 999.0))
    return round(
        0.4 * clamp(100 - spread / max_spread * 100)
        + 0.4 * clamp(depth / min_depth * 100)
        + 0.2 * clamp(100 - slippage / max_slippage * 100),
        2,
    )


def _normalized_weights(weights: Dict[str, Any], fallback: Dict[str, float]) -> Dict[str, float]:
    clean = {key: max(0.0, _finite_float(weights.get(key), fallback[key])) for key in fallback}
    total = sum(clean.values())
    if total <= 0:
        return fallback.copy()
    return {key: value / total for key, value in clean.items()}


def _build_targets(feat: Dict[str, Any]) -> Dict[str, float]:
    """ATR multiples are explicitly not called R-multiples; no stop-risk equivalence is implied."""
    entry = float(feat["close"])
    atr = max(_finite_float(feat.get("atr"), 0.0), entry * 0.002)
    overhead = feat.get("next_resistance")
    targets: Dict[str, float] = {
        "ATR_2x": round(entry + 2 * atr, 10),
        "ATR_3x": round(entry + 3 * atr, 10),
    }
    if overhead is not None and _finite_float(overhead, 0.0) > entry:
        targets["nearest_overhead_resistance"] = round(float(overhead), 10)
    # These are hypothetical scenarios, not price targets or expected returns.
    targets["scenario_+15%"] = round(entry * 1.15, 10)
    targets["scenario_+30%"] = round(entry * 1.30, 10)
    targets["scenario_+50%"] = round(entry * 1.50, 10)
    targets["scenario_+80%"] = round(entry * 1.80, 10)
    return targets


def evaluate_signal(
    symbol: str,
    state_name: SymbolState,
    feat: Dict[str, Any],
    liquidity: Optional[Dict[str, float]],
    regime: MarketRegime,
    settings: Dict[str, Any],
) -> SignalDecision:
    strat = settings.get("strategy", {})
    scoring = settings.get("scoring", {})
    entry = _finite_float(feat.get("close"), 0.0)

    def no_trade(reason: str, score: Optional[ScoreBreakdown] = None) -> SignalDecision:
        return SignalDecision("NO_TRADE", state_name.value, symbol, score, [reason], entry)

    if not feat.get("valid", False) or entry <= 0:
        return no_trade("Invalid/insufficient candle data")
    if state_name in (SymbolState.PUMP_RISK, SymbolState.LATE_EXTENSION, SymbolState.INSUFFICIENT_DATA, SymbolState.DOWNTREND, SymbolState.SIDEWAYS):
        return no_trade(f"Rejected state: {state_name.value}")

    rs = _finite_float(feat.get("relative_strength_72h"), 0.0)
    rs_valid = bool(feat.get("relative_strength_valid", False))
    if regime == MarketRegime.STRONG_BEAR:
        # No setup class is exempt: a breakout can fail too when BTC is in a sharp selloff.
        required_rs = float(strat.get("strong_bear_requires_relative_strength", 3.0))
        if not rs_valid or rs < required_rs:
            return no_trade(
                "BTC regime is strongly bearish and this setup lacks verified relative strength "
                f"of at least {required_rs:.1f}%"
            )

    ticker_price = _finite_float(feat.get("ticker_last_price"), 0.0)
    max_drift = float(strat.get("max_drift_from_closed_candle_pct", 3.0))
    if ticker_price > 0:
        drift_pct = abs(ticker_price / entry - 1.0) * 100.0
        if drift_pct > max_drift:
            return no_trade(f"Current ticker is {drift_pct:.2f}% away from the last closed 1h candle; stale entry reference")

    ticker_spread = max(0.0, _finite_float(feat.get("ticker_spread_pct"), 0.0))
    book_spread = max(0.0, _finite_float((liquidity or {}).get("spread_pct"), 0.0))
    spread = max(ticker_spread, book_spread)
    max_spread = float(strat.get("max_spread_pct_signal", 0.6))
    if spread > max_spread:
        return no_trade(f"Spread too high ({spread:.3f}% > {max_spread:.3f}%)")

    # These are hard safety/quality gates when book data is available. Previously they
    # only reduced a weighted score, allowing very thin/expensive-to-enter pairs through.
    if liquidity is None and bool(strat.get("require_orderbook_for_signal", True)):
        return no_trade("Order-book data unavailable; depth and slippage cannot be verified")
    depth_min = float(strat.get("min_depth_usd", 3000.0))
    max_slippage = float(strat.get("max_est_slippage_pct", 0.5))
    if liquidity is not None:
        bid_depth = _finite_float(liquidity.get("bid_depth_1pct_usd"), 0.0)
        ask_depth = _finite_float(liquidity.get("ask_depth_1pct_usd"), 0.0)
        if min(bid_depth, ask_depth) < depth_min:
            return no_trade(f"Insufficient two-sided depth: min(bid,ask)~{min(bid_depth, ask_depth):,.0f} USDT < ~{depth_min:,.0f} USDT quote-value")
        slippage = _finite_float(liquidity.get("est_slippage_pct"), 999.0)
        if slippage > max_slippage:
            return no_trade(f"Estimated entry slippage for the configured quote-notional {slippage:.3f}% exceeds {max_slippage:.3f}% limit")

    headroom_raw = feat.get("headroom_pct")
    headroom_known = headroom_raw is not None and math.isfinite(_finite_float(headroom_raw, float("nan")))
    headroom_pct = _finite_float(headroom_raw, 0.0) if headroom_known else None
    min_headroom = float(strat.get("min_headroom_pct", 8.0))
    if state_name in (SymbolState.ACCUMULATION, SymbolState.EARLY_REVERSAL) and headroom_known and headroom_pct < min_headroom:
        return no_trade(f"Insufficient room to nearest observed overhead resistance: {headroom_pct:.2f}% < {min_headroom:.2f}%")
    if state_name == SymbolState.BREAKOUT and headroom_known and headroom_pct < min_headroom:
        return no_trade(f"Insufficient room to identifiable overhead resistance: {headroom_pct:.2f}% < {min_headroom:.2f}%")

    drawdown = _finite_float(feat.get("drawdown_from_lookback_high_pct"), 0.0)
    min_drawdown = float(strat.get("min_drawdown_from_high_pct", 12.0))
    if state_name in (SymbolState.ACCUMULATION, SymbolState.EARLY_REVERSAL) and drawdown < min_drawdown:
        return no_trade(f"Prior-range drawdown {drawdown:.1f}% is below the {min_drawdown:.1f}% early-setup minimum")

    rvol = _finite_float(feat.get("rvol"), 0.0)
    runup = _finite_float(feat.get("runup_from_support_pct"), 0.0)
    structure = 25.0
    if feat.get("higher_low"): structure += 25
    if feat.get("higher_high"): structure += 15
    if feat.get("close_above_ema20"): structure += 15
    if feat.get("close_above_ema50"): structure += 10
    if feat.get("uptrend_4h"): structure += 10
    if feat.get("downtrend_4h"): structure -= 10
    structure = clamp(structure)

    # Accumulation score includes actual prior decline, not just a collection of booleans.
    decline_component = clamp(drawdown / 25.0 * 100.0)
    accumulation = clamp(
        10
        + 20 * bool(feat.get("atr_contraction"))
        + 20 * bool(feat.get("range_contraction"))
        + 15 * bool(feat.get("higher_low"))
        + 10 * bool(feat.get("volume_dry_up"))
        + 0.25 * decline_component
    )
    if state_name == SymbolState.ACCUMULATION and (feat.get("volume_dry_up") or rvol < 0.9):
        volume_score = 60.0
    else:
        volume_score = clamp(25 + max(0.0, rvol - 0.7) * 35)
    breakout_score = clamp(85 if state_name == SymbolState.BREAKOUT else (45 if entry >= _finite_float(feat.get("resistance"), float("inf")) * 0.97 else 20))
    relative_score = clamp(50 + rs * 4) if rs_valid else 40.0
    liquidity_score = _liquidity_score(liquidity, settings)

    # Full headroom score requires 30% of actual overhead room. Unknown resistance is
    # conservative/unknown, never treated as evidence of unlimited upside.
    headroom_score = clamp(headroom_pct / float(strat.get("headroom_full_score_pct", 30.0)) * 100) if headroom_known else 35.0
    breakout_fallback = {"structure": .20, "accumulation": .08, "volume": .20, "breakout": .20, "relative_strength": .10, "liquidity": .12, "headroom": .10}
    early_fallback = {"structure": .22, "accumulation": .22, "volume": .10, "breakout": .06, "relative_strength": .12, "liquidity": .12, "headroom": .16}
    is_breakout = state_name == SymbolState.BREAKOUT
    weights_key = "breakout_weights" if is_breakout else "early_weights"
    weights = _normalized_weights(scoring.get(weights_key, {}), breakout_fallback if is_breakout else early_fallback)
    component_scores = {
        "structure": structure,
        "accumulation": accumulation,
        "volume": volume_score,
        "breakout": breakout_score,
        "relative_strength": relative_score,
        "liquidity": liquidity_score,
        "headroom": headroom_score,
    }
    raw = sum(weights[key] * component_scores[key] for key in weights)

    penalties = 0.0
    if regime == MarketRegime.STRONG_BEAR:
        penalties += float(scoring.get("penalties", {}).get("strong_bear_market", 8.0))
    elif regime == MarketRegime.BEAR:
        penalties += float(scoring.get("penalties", {}).get("bear_market", 4.0))
    if runup > float(strat.get("max_runup_from_support_pct", 35.0)) * 0.75:
        penalties += float(scoring.get("penalties", {}).get("late_entry", 8.0))
    if liquidity is None:
        penalties += float(scoring.get("penalties", {}).get("unknown_orderbook", 8.0))
    if not rs_valid:
        penalties += float(scoring.get("penalties", {}).get("unknown_relative_strength", 3.0))
    elif state_name in (SymbolState.ACCUMULATION, SymbolState.EARLY_REVERSAL) and rs < float(strat.get("min_relative_strength_72h", -5.0)):
        penalties += float(scoring.get("penalties", {}).get("weak_relative_strength", 5.0))
    if headroom_known and headroom_pct < min_headroom * 1.5:
        penalties += float(scoring.get("penalties", {}).get("near_resistance", 5.0))

    final = clamp(raw - penalties)
    score = ScoreBreakdown(
        round(structure, 2), round(accumulation, 2), round(volume_score, 2), round(breakout_score, 2),
        round(relative_score, 2), round(liquidity_score, 2), round(headroom_score, 2), round(penalties, 2), round(final, 2)
    )

    confirmed_threshold = float(scoring.get("confirmed_threshold", 65.0))
    early_threshold = float(scoring.get("early_threshold", 55.0))
    action = "NO_TRADE"
    reasons: List[str] = []
    if is_breakout and final >= confirmed_threshold and liquidity_score >= float(strat.get("min_liquidity_score_confirmed", 35)):
        action = "CONFIRMED_BREAKOUT"
        reasons.append("Prior-range breakout passed volume, spread, depth, slippage and scoring gates")
    elif state_name in (SymbolState.EARLY_REVERSAL, SymbolState.ACCUMULATION) and bool(strat.get("allow_early_setup", True)) and final >= early_threshold and liquidity_score >= float(strat.get("min_liquidity_score_early", 35)):
        action = "EARLY_SETUP"
        reasons.append("Early transition candidate after a material decline; confirmation is incomplete and failure risk is higher")
        if state_name == SymbolState.ACCUMULATION:
            reasons.append("Base/absorption-like conditions are a hypothesis, not proof of institutional accumulation")
    else:
        reasons.append(f"Score/state gate not met: {final:.1f}/100")

    if not headroom_known:
        reasons.append("No confirmed overhead resistance was identified; headroom score is conservative/unknown")
    if liquidity is None:
        reasons.append("Order-book depth/slippage could not be verified; conservative score penalty applied")
    if not rs_valid:
        reasons.append("BTC-relative-strength comparison unavailable; neutral-to-conservative treatment applied")
    reasons.append(f"Signal score {final:.1f}/100 (not a probability)")

    atr = max(_finite_float(feat.get("atr"), 0.0), entry * 0.002)
    support = _finite_float(feat.get("support"), entry - atr)
    invalidation_atr = float(settings.get("risk", {}).get("invalidation_atr_multiplier", 0.5))
    structural = support - invalidation_atr * atr
    invalidation = min(entry - atr * 0.5, structural)
    if not math.isfinite(invalidation) or invalidation <= 0 or invalidation >= entry:
        invalidation = entry * 0.95
    return SignalDecision(action, state_name.value, symbol, score, reasons, entry, round(invalidation, 10), _build_targets(feat))
