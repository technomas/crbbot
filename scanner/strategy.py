"""Setup-stage classification and multi-timeframe alignment."""

from __future__ import annotations

from typing import Any

from scanner.config import Config
from scanner.models import SetupStage


def _num(feat: dict[str, Any], key: str, default: float | None = None) -> float | None:
    v = feat.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if v == v else default


def timeframe_alignment(feat: dict[str, Any]) -> dict[str, Any]:
    biases = {
        "1d": feat.get("bias_1d"), "4h": feat.get("bias_4h"), "1h": feat.get("bias_1h"),
        "15m": feat.get("bias_15m"), "5m": feat.get("bias_5m"),
    }
    available = {k: v for k, v in biases.items() if v is not None}
    bull = sum(1 for v in available.values() if v == "BULL")
    bear = sum(1 for v in available.values() if v == "BEAR")
    neutral = sum(1 for v in available.values() if v == "NEUTRAL")
    b4, b1, b15 = biases["4h"], biases["1h"], biases["15m"]
    conflict = False
    if b4 in ("BULL", "BEAR") and b1 in ("BULL", "BEAR") and b4 != b1:
        if b15 is None or b15 != b4:
            conflict = True
    if biases["1d"] == "BEAR" and b4 == "BEAR" and b1 == "BULL":
        conflict = True
    aligned_bull = bull >= 3 and bear == 0
    return {
        "biases": biases, "available": len(available), "bull_count": bull, "bear_count": bear,
        "neutral_count": neutral, "conflict": conflict, "aligned_bull": aligned_bull,
        "has_15m": biases["15m"] is not None, "has_5m": biases["5m"] is not None,
    }


def classify_stage(feat: dict[str, Any], cfg: Config) -> tuple[SetupStage, list[str]]:
    """Classify the setup stage. Stage is not a trade recommendation by itself."""
    if not feat.get("valid"):
        return SetupStage.NO_SETUP, ["No valid feature snapshot"]
    tfs = feat.get("tf", {})
    c4, c1, c15 = tfs.get("4h"), tfs.get("1h"), tfs.get("15m")
    if c1 is None or c4 is None:
        return SetupStage.NO_SETUP, ["Missing closed 4h or 1h context"]
    close = _num(feat, "close", 0.0) or 0.0
    atr = _num(feat, "atr")
    rvol = _num(feat, "rvol", 0.0) or 0.0
    candle_range = _num(feat, "candle_range_pct", 0.0) or 0.0
    runup = _num(feat, "runup_from_swing_pct")
    reasons: list[str] = []

    # Chase-risk and late-extension guards come first.
    pump_rvol = cfg.num("strategy.pump_rvol")
    pump_range = cfg.num("strategy.pump_range_pct")
    pump_runup = cfg.num("strategy.pump_runup_pct")
    if rvol >= pump_rvol and candle_range >= pump_range and (runup is not None and runup >= pump_runup):
        return SetupStage.PUMP_RISK, ["Extreme relative volume, range, and run-up: chase risk"]
    max_runup = cfg.num("strategy.max_runup_from_swing_pct")
    if runup is not None and runup > max_runup:
        return SetupStage.LATE_EXTENSION, [f"Run-up from confirmed swing low {runup:.1f}% > {max_runup:.1f}%: late"]
    prior_res = _num(feat, "prior_resistance")
    margin_atr = _num(feat, "breakout_margin_atr")
    margin_pct = _num(feat, "breakout_margin_pct")
    max_break_dist = cfg.num("strategy.max_breakout_distance_atr")
    if prior_res is not None and close > prior_res and margin_atr is not None and margin_atr > max_break_dist:
        return SetupStage.LATE_EXTENSION, [f"Price {margin_atr:.2f} ATR above broken resistance: late chase"]

    # 1) Confirmed breakout on closed 1h candle.
    min_margin_atr = cfg.num("strategy.min_breakout_margin_atr")
    min_rvol_break = cfg.num("strategy.min_rvol_breakout")
    min_close_loc = cfg.num("strategy.min_breakout_close_location")
    close_loc = _num(feat, "close_location", 0.0) or 0.0
    hh_4h = bool(c4["structure"].get("hh"))
    hl_4h = bool(c4["structure"].get("hl"))
    choch_4h = bool(c4["structure"].get("choch_up"))
    bos_4h = bool(c4["structure"].get("bos_up"))
    bias_4h = feat.get("bias_4h")
    bias_1d = feat.get("bias_1d")
    if (prior_res is not None and close > prior_res
            and (margin_atr is not None and margin_atr >= min_margin_atr)
            and rvol >= min_rvol_break and close_loc >= min_close_loc):
        reasons.append(
            f"1h close {margin_pct:.2f}% above prior resistance with RVOL {rvol:.2f} and close location {close_loc:.2f}"
        )
        if c15 is not None and feat.get("bias_15m") == "BULL":
            reasons.append("15m structure/momentum confirms the breakout")
        return SetupStage.CONFIRMED_BREAKOUT, reasons

    ext_atr = _num(feat, "extension_from_swing_atr", 0.0) or 0.0
    ratio_4h = _num(feat, "range_contraction_ratio_4h", 1.0) or 1.0
    atr_ratio_4h = _num(feat, "atr_contraction_ratio_4h", 1.0) or 1.0
    dryup_4h = _num(feat, "volume_dryup_ratio_4h", 1.0) or 1.0
    absorption_4h = _num(feat, "absorption_score_4h", 0.0) or 0.0
    sweep_4h = feat.get("sweep_4h")
    bias_1h = feat.get("bias_1h")
    c1_above_fast = bool(c1.get("above_ema_fast"))
    c1_above_slow = bool(c1.get("above_ema_slow"))

    # 2) Early reversal: a transition, not an established uptrend.
    transition = (c4["structure"].get("trend") != "UP") or choch_4h or (bias_1d != "BULL")
    reversal_4h = choch_4h or (hl_4h and bias_4h != "BEAR" and (c4.get("above_ema_fast") or c4.get("above_ema_slow")))
    reversal_1h = bool(c1["structure"].get("choch_up") or c1["structure"].get("hl")) and c1_above_fast
    if transition and reversal_4h and reversal_1h and bias_1h != "BEAR" and ext_atr <= 4.0:
        reasons.append("Transition from weak structure: higher-low/reclaim on 4h and 1h")
        if choch_4h:
            reasons.append("4h change of character (CHoCH) to the upside")
        if rvol >= 1.0:
            reasons.append(f"RVOL {rvol:.2f} supports the reversal attempt")
        return SetupStage.EARLY_REVERSAL, reasons

    # 3) Pre-breakout: below resistance, with improving base conditions.
    res = _num(feat, "resistance")
    dist_atr = _num(feat, "distance_to_resistance_atr")
    dist_pct = _num(feat, "distance_to_resistance_pct")
    near = False
    if res is not None and dist_atr is not None and dist_pct is not None:
        near = (0 <= dist_atr <= cfg.num("strategy.prebreakout_max_dist_atr")
                and 0 <= dist_pct <= cfg.num("strategy.prebreakout_max_dist_pct"))
    base_improving = (ratio_4h <= 0.95 or atr_ratio_4h <= 0.95)
    demand_improving = (dryup_4h <= 0.95 or absorption_4h >= 0.40)
    if near and hl_4h and base_improving and demand_improving and bias_4h != "BEAR" and bias_1h != "BEAR":
        reasons.append(f"Price within {dist_atr:.2f} ATR of resistance with a higher low and base compression")
        if rvol >= 0.9 or (_num(feat, "rvol_4h", 0.0) or 0.0) >= 0.9:
            reasons.append("Volume is stable or improving near resistance")
        return SetupStage.PRE_BREAKOUT, reasons

    # 4) Early accumulation: base hypothesis, not proof of institutional buying.
    sup = _num(feat, "support")
    near_support = sup is not None and atr is not None and (close - sup) <= 2.0 * atr
    inside_va = bool(feat.get("inside_value_area_4h"))
    accumulation = (
        (ratio_4h <= cfg.num("strategy.range_contraction_ratio")
         or atr_ratio_4h <= cfg.num("strategy.atr_contraction_ratio"))
        and hl_4h
        and (dryup_4h <= cfg.num("strategy.volume_dryup_ratio") or absorption_4h >= 0.45 or sweep_4h is not None)
        and ((runup is None) or runup <= 20.0)
        and (near_support or inside_va or bias_4h == "NEUTRAL")
    )
    if accumulation:
        reasons.append("Potential base: equal-window range/ATR contraction with a higher low")
        if dryup_4h <= cfg.num("strategy.volume_dryup_ratio"):
            reasons.append("Volume dry-up versus the prior equal window")
        if absorption_4h >= 0.45:
            reasons.append("High volume-effort with limited price result (absorption-like behavior)")
        if sweep_4h is not None:
            reasons.append("Recent sweep of support followed by a reclaim")
        return SetupStage.EARLY_ACCUMULATION, reasons

    if hh_4h and bos_4h and bias_4h == "BULL" and c1_above_fast and c1_above_slow:
        return SetupStage.NO_SETUP, ["Established uptrend but no nearby breakout or transition setup: no setup, no signal"]
    return SetupStage.NO_SETUP, ["No qualifying accumulation, reversal, pre-breakout, or breakout setup"]
