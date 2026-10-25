"""Deterministic scoring and signal decisions. Scores are not probabilities."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import math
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
    value = float(v)
    if not math.isfinite(value):
        return low
    return max(low, min(high, value))

def _liquidity_score(liq: Optional[Dict[str, float]], settings: Dict[str, Any]) -> float:
    # Unknown order-book data is neutral/conservative, not an automatic hard rejection.
    if not liq:
        return float(settings.get("strategy", {}).get("unknown_liquidity_score", 45.0))
    s = settings.get("strategy", {})
    max_spread = max(0.01, float(s.get("max_spread_pct_signal", 0.6)))
    min_depth = max(1.0, float(s.get("min_depth_usd", 3000)))
    max_slippage = max(0.01, float(s.get("max_est_slippage_pct", 0.5)))
    spread = max(0.0, float(liq.get("spread_pct", 999)))
    depth = min(float(liq.get("bid_depth_1pct_usd", 0)), float(liq.get("ask_depth_1pct_usd", 0)))
    slip = max(0.0, float(liq.get("est_slippage_pct", 999)))
    return round(0.4 * clamp(100 - spread / max_spread * 100) + 0.4 * clamp(depth / min_depth * 100) + 0.2 * clamp(100 - slip / max_slippage * 100), 2)

def _build_targets(feat: Dict[str, Any], invalidation_price: float) -> Dict[str, float]:
    entry = float(feat["close"])
    atr = max(float(feat.get("atr", 0)), entry * 0.002)
    resistance = float(feat.get("next_resistance", float("nan")))
    targets: Dict[str, float] = {}
    # R targets use the actual distance to invalidation; ATR multiples are named separately.
    risk_per_unit = entry - invalidation_price
    if risk_per_unit > 0:
        targets["2R"] = round(entry + 2 * risk_per_unit, 10)
        targets["3R"] = round(entry + 3 * risk_per_unit, 10)
    targets["ATR_2x"] = round(entry + 2 * atr, 10)
    targets["ATR_3x"] = round(entry + 3 * atr, 10)
    if math.isfinite(resistance) and resistance > entry:
        targets["next_resistance"] = round(resistance, 10)
    # These are illustrative upside scenarios, not forecasts or probability estimates.
    targets["scenario_+15%"] = round(entry * 1.15, 10)
    targets["scenario_+30%"] = round(entry * 1.30, 10)
    targets["scenario_+50%"] = round(entry * 1.50, 10)
    targets["scenario_+80%"] = round(entry * 1.80, 10)
    return targets

def evaluate_signal(symbol: str, state_name: SymbolState, feat: Dict[str, Any], liquidity: Optional[Dict[str, float]], regime: MarketRegime, settings: Dict[str, Any]) -> SignalDecision:
    strat = settings.get("strategy", {}); scoring = settings.get("scoring", {})
    def no_trade(reason: str, score: Optional[ScoreBreakdown] = None) -> SignalDecision:
        return SignalDecision("NO_TRADE", state_name.value, symbol, score, [reason], float(feat.get("close", 0)))
    if not feat.get("valid", False):
        return no_trade("Invalid/insufficient candle data")
    if state_name in (SymbolState.PUMP_RISK, SymbolState.LATE_EXTENSION, SymbolState.INSUFFICIENT_DATA):
        return no_trade(f"Rejected state: {state_name.value}")

    rs = float(feat.get("relative_strength_72h", 0))
    if strat.get("require_btc_context", True) and feat.get("relative_strength_valid") is False:
        return no_trade("BTC relative-strength context is unavailable or not timestamp-aligned")
    min_rs = float(strat.get("min_relative_strength_72h", -5.0))
    if feat.get("relative_strength_valid", True) and rs < min_rs:
        return no_trade(f"Relative strength vs BTC is too weak ({rs:.2f}% < {min_rs:.2f}%)")
    if regime == MarketRegime.STRONG_BEAR and rs < float(strat.get("strong_bear_requires_relative_strength", 3.0)):
        # In strong BTC sell-offs, a signal needs demonstrable relative strength,
        # including a breakout; the breakout label does not waive market-risk checks.
        return no_trade("BTC regime is strongly bearish and relative strength is insufficient")

    rsi_value = float(feat.get("rsi14", 50.0))
    if state_name == SymbolState.BREAKOUT:
        rsi_limit = float(strat.get("max_rsi_for_breakout", 82.0))
    else:
        rsi_limit = float(strat.get("max_rsi_for_early", 76.0))
    if rsi_value > rsi_limit:
        return no_trade(f"RSI too extended for {state_name.value} ({rsi_value:.1f} > {rsi_limit:.1f})")

    # Use the worse of independently observed ticker and order-book spreads; a
    # favorable snapshot from one endpoint must not mask a bad spread from the other.
    observed_spreads = []
    ticker_spread = feat.get("ticker_spread_pct")
    if ticker_spread is not None:
        try:
            ticker_spread_value = float(ticker_spread)
        except (TypeError, ValueError):
            return no_trade("Invalid ticker spread data")
        if not math.isfinite(ticker_spread_value) or ticker_spread_value < 0:
            return no_trade("Invalid ticker spread data")
        observed_spreads.append(ticker_spread_value)
    if liquidity is not None:
        try:
            book_spread_value = float(liquidity.get("spread_pct", 999))
        except (TypeError, ValueError):
            return no_trade("Invalid order-book spread data")
        if not math.isfinite(book_spread_value) or book_spread_value < 0:
            return no_trade("Invalid order-book spread data")
        observed_spreads.append(book_spread_value)
    if not observed_spreads:
        observed_spreads.append(999.0)
    spread = max(observed_spreads)
    if spread > float(strat.get("max_spread_pct_signal", 0.6)):
        return no_trade(f"Spread too high ({spread:.3f}%)")
    if state_name == SymbolState.BREAKOUT and feat.get("headroom_pct", 0) < float(strat.get("min_headroom_pct", 8)):
        return no_trade("Insufficient room to next resistance for a breakout entry")

    rvol = float(feat.get("rvol", 0)); runup = float(feat.get("runup_from_support_pct", 0))
    structure = 35.0
    if feat.get("higher_low"): structure += 20
    if feat.get("higher_high"): structure += 15
    if feat.get("close_above_ema20"): structure += 15
    if feat.get("close_above_ema50"): structure += 10
    if feat.get("uptrend_4h"): structure += 5
    if feat.get("downtrend_4h"): structure -= 10
    structure = clamp(structure)

    accumulation = 20 + 25 * bool(feat.get("atr_contraction")) + 25 * bool(feat.get("range_contraction")) + 20 * bool(feat.get("higher_low")) + 10 * bool(feat.get("volume_dry_up"))
    accumulation = clamp(accumulation)
    # Dry-up is constructive in a base; RVOL is scored contextually rather than penalizing it blindly.
    if state_name == SymbolState.ACCUMULATION and (feat.get("volume_dry_up") or rvol < 0.9):
        volume_score = 65.0
    else:
        volume_score = clamp(25 + max(0, rvol - 0.7) * 35)
    breakout_score = clamp(85 if state_name == SymbolState.BREAKOUT else (45 if feat.get("close", 0) >= feat.get("resistance", float("inf")) * 0.97 else 20))
    relative_score = clamp(50 + rs * 4)
    liq_score = _liquidity_score(liquidity, settings)
    headroom_pct = float(feat.get("headroom_pct", 0))
    headroom_score = clamp(headroom_pct / max(1.0, float(strat.get("min_headroom_pct", 8)) * 2) * 100)

    # Separate weights for early transition vs confirmed breakout. This avoids making
    # breakout volume dominate an accumulation signal by definition.
    if state_name == SymbolState.BREAKOUT:
        default_weights = {"structure": .20, "accumulation": .08, "volume": .20, "breakout": .20, "relative_strength": .10, "liquidity": .12, "headroom": .10}
    else:
        default_weights = {"structure": .22, "accumulation": .22, "volume": .10, "breakout": .06, "relative_strength": .12, "liquidity": .12, "headroom": .16}
    # Respect configured weights, while normalizing to prevent totals other than 1
    # from inflating or suppressing the score. Missing/invalid values use defaults.
    state_key = "breakout" if state_name == SymbolState.BREAKOUT else "early"
    by_state = scoring.get("weights_by_state", {})
    # Prefer explicitly separate state-specific weights. Keep legacy global weights
    # compatible, but do not let them silently override defaults when by-state weights exist.
    configured = by_state.get(state_key) if isinstance(by_state, dict) else None
    if not isinstance(configured, dict):
        configured = scoring.get("weights", {})
    weights = {}
    for name, default in default_weights.items():
        try:
            value = float(configured.get(name, default))
            weights[name] = value if math.isfinite(value) and value >= 0 else default
        except (TypeError, ValueError):
            weights[name] = default
    total_weight = sum(weights.values())
    if total_weight <= 0:
        weights = default_weights
        total_weight = sum(weights.values())
    weights = {name: value / total_weight for name, value in weights.items()}
    components = {"structure": structure, "accumulation": accumulation, "volume": volume_score,
                  "breakout": breakout_score, "relative_strength": relative_score,
                  "liquidity": liq_score, "headroom": headroom_score}
    raw = sum(weights[name] * components[name] for name in weights)
    penalties = 0.0
    if regime == MarketRegime.STRONG_BEAR: penalties += float(scoring.get("penalties", {}).get("strong_bear_market", 8))
    if runup > float(strat.get("max_runup_from_support_pct", 35)) * .75: penalties += float(scoring.get("penalties", {}).get("late_entry", 8))
    if liquidity and min(float(liquidity.get("bid_depth_1pct_usd", 0)), float(liquidity.get("ask_depth_1pct_usd", 0))) < float(strat.get("min_depth_usd", 3000)):
        penalties += float(scoring.get("penalties", {}).get("low_depth", 5))
    final = clamp(raw - penalties)
    score = ScoreBreakdown(round(structure,2), round(accumulation,2), round(volume_score,2), round(breakout_score,2), round(relative_score,2), round(liq_score,2), round(headroom_score,2), round(penalties,2), round(final,2))

    confirmed_threshold = float(scoring.get("confirmed_threshold", 65))
    early_threshold = float(scoring.get("early_threshold", 48))
    action = "NO_TRADE"
    reasons: List[str] = []
    if state_name == SymbolState.BREAKOUT and final >= confirmed_threshold and liq_score >= float(strat.get("min_liquidity_score_confirmed", 35)):
        action = "CONFIRMED_BREAKOUT"; reasons.append("Confirmed setup: close above prior resistance and relative volume expansion")
    elif state_name in (SymbolState.EARLY_REVERSAL, SymbolState.ACCUMULATION) and bool(strat.get("allow_early_setup", True)) and final >= early_threshold and liq_score >= float(strat.get("min_liquidity_score_early", 25)):
        action = "EARLY_SETUP"
        reasons.append("Early transition candidate; confirmation is incomplete and failure risk is higher")
        if state_name == SymbolState.ACCUMULATION: reasons.append("Base/absorption-like conditions are a hypothesis, not proof of institutional accumulation")
    else:
        reasons.append(f"Score/state gate not met: {final:.1f}/100")

    entry = float(feat["close"]); atr = max(float(feat.get("atr", 0)), entry * .002)
    structural = float(feat.get("support", entry - atr)) - float(settings.get("risk", {}).get("invalidation_atr_multiplier", .5)) * atr
    invalidation = min(entry - atr * .5, structural)
    if invalidation <= 0 or invalidation >= entry: invalidation = entry * .95
    invalidation = round(invalidation, 10)
    return SignalDecision(action, state_name.value, symbol, score, reasons + [f"Signal score {final:.1f}/100 (not a probability)"], entry, invalidation, _build_targets(feat, invalidation))
