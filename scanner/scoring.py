"""Multi-factor scoring. Scores are rankings, never probabilities."""

from __future__ import annotations

import math
from typing import Any

from scanner.config import Config
from scanner.models import MarketRegime, ScoreBreakdown, SetupStage, TradePlan


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def _n(feat: dict[str, Any], key: str, default: float | None = None) -> float | None:
    v = feat.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if v == v else default


def _ctx(feat: dict[str, Any], tf: str) -> dict[str, Any]:
    return (feat.get("tf") or {}).get(tf) or {}


def structure_factor(feat: dict[str, Any]) -> float:
    c4, c1 = _ctx(feat, "4h"), _ctx(feat, "1h")
    s4 = c4.get("structure") or {}
    s1 = c1.get("structure") or {}
    s = 25.0
    s += 15.0 if s4.get("hl") else 0.0
    s += 10.0 if s4.get("hh") else 0.0
    s += 15.0 if s4.get("choch_up") else 0.0
    s += 10.0 if s4.get("bos_up") else 0.0
    s += 10.0 if feat.get("bias_4h") == "BULL" else (-10.0 if feat.get("bias_4h") == "BEAR" else 0.0)
    s += 10.0 if (s1.get("choch_up") or s1.get("hl")) else 0.0
    s += 10.0 if feat.get("bias_1d") == "BULL" else (-10.0 if feat.get("bias_1d") == "BEAR" else 0.0)
    s += 5.0 if c1.get("above_ema_fast") else -5.0
    return clamp(s)


def accumulation_factor(feat: dict[str, Any]) -> float:
    ratio = _n(feat, "range_contraction_ratio_4h", 1.0) or 1.0
    atr_ratio = _n(feat, "atr_contraction_ratio_4h", 1.0) or 1.0
    dryup = _n(feat, "volume_dryup_ratio_4h", 1.0) or 1.0
    absorption = _n(feat, "absorption_score_4h", 0.0) or 0.0
    vcp = _n(feat, "vcp_pullback_ratio_4h")
    s4 = _ctx(feat, "4h").get("structure") or {}
    s = 20.0
    if ratio <= 0.85:
        s += 25.0
    elif ratio <= 0.95:
        s += 12.0
    if atr_ratio <= 0.90:
        s += 15.0
    elif atr_ratio <= 1.0:
        s += 7.0
    if dryup <= 0.85:
        s += 15.0
    elif dryup <= 1.0:
        s += 7.0
    s += min(20.0, absorption / 0.70 * 20.0)
    if feat.get("sweep_4h") is not None:
        s += 10.0
    if vcp is not None and vcp < 0.8:
        s += 10.0
    if s4.get("hl"):
        s += 5.0
    return clamp(s)


def volume_factor(feat: dict[str, Any]) -> float:
    rvol = _n(feat, "rvol", 1.0) or 1.0
    s = clamp(50.0 + 35.0 * math.log2(max(rvol, 0.05)))
    rvol_pct = _n(feat, "rvol_percentile")
    if rvol_pct is not None and rvol_pct >= 70:
        s += 10.0
    cmf = _n(feat, "cmf", 0.0) or 0.0
    if cmf > 0.05:
        s += 8.0
    elif cmf < -0.05:
        s -= 8.0
    if (_n(feat, "obv_slope", 0.0) or 0.0) > 0:
        s += 8.0
    else:
        s -= 4.0
    if (_n(feat, "rvol_4h", 0.0) or 0.0) > 1.2:
        s += 6.0
    rvol15 = _n(feat, "rvol_percentile_15m")
    if rvol15 is not None and rvol15 >= 60:
        s += 6.0
    flow = feat.get("flow")
    if flow:
        taker_buy = _n(flow, "taker_buy_ratio")
        if taker_buy is not None:
            s += max(-10.0, min(10.0, (taker_buy - 0.5) * 40.0))
        large_buy = _n(flow, "large_buy_ratio")
        if large_buy is not None and large_buy > 0.55:
            s += 4.0
    return clamp(s)


def relative_strength_factor(feat: dict[str, Any]) -> float:
    values: list[float] = []
    weights: list[float] = []
    for key, weight in (("rs_btc_24", 0.20), ("rs_btc_72", 0.30), ("rs_btc_168", 0.25), ("rs_eth_72", 0.25)):
        v = _n(feat, key)
        if v is not None:
            values.append(clamp(50.0 + 3.0 * v))
            weights.append(weight)
    if not values:
        return 50.0
    score = sum(v * w for v, w in zip(values, weights)) / sum(weights)
    btc_vals = [_n(feat, k) for k in ("rs_btc_24", "rs_btc_72", "rs_btc_168")]
    btc_vals = [v for v in btc_vals if v is not None]
    if len(btc_vals) >= 2 and all(v > 0 for v in btc_vals):
        score += 5.0
    rs72 = _n(feat, "rs_btc_72")
    if rs72 is not None and rs72 < 0:
        score -= 5.0
    return clamp(score)


def liquidity_factor(feat: dict[str, Any], cfg: Config) -> float:
    liq = feat.get("liquidity")
    if not liq:
        return cfg.num("strategy.unknown_liquidity_score")
    max_spread = max(0.01, cfg.num("strategy.max_spread_pct_signal"))
    min_depth = max(1.0, cfg.num("strategy.min_depth_usd"))
    max_slip = max(0.01, cfg.num("strategy.max_est_slippage_pct"))
    spread = max(0.0, float(liq.get("spread_pct", 999.0)))
    depth = float(liq.get("depth_min_usd", 0.0))
    slip = max(0.0, float(liq.get("est_slippage_pct", 999.0)))
    spread_s = clamp(100.0 - spread / max_spread * 100.0)
    depth_s = clamp(depth / min_depth * 100.0)
    slip_s = clamp(100.0 - slip / max_slip * 100.0)
    imbalance = float(liq.get("bid_ask_imbalance", liq.get("imbalance", 0.0)) or 0.0)
    imbalance_s = clamp(50.0 + 50.0 * imbalance)
    if liq.get("source") == "proxy":
        qv = float(liq.get("quote_volume_24h_usd", 0.0))
        volume_s = clamp(20.0 + 20.0 * math.log10(max(qv, 1.0) / 1e5))
        return clamp(0.50 * volume_s + 0.20 * spread_s + 0.30 * slip_s)
    return clamp(0.30 * spread_s + 0.35 * depth_s + 0.25 * slip_s + 0.10 * imbalance_s)


def momentum_factor(feat: dict[str, Any]) -> float:
    s = 25.0
    if (_n(feat, "macd_hist", 0.0) or 0.0) > 0:
        s += 12.0
    if (_n(feat, "macd_hist_slope3", 0.0) or 0.0) > 0:
        s += 12.0
    if (_n(feat, "rsi_slope3", 0.0) or 0.0) > 0:
        s += 10.0
    rsi = _n(feat, "rsi14")
    if rsi is not None and 45.0 <= rsi <= 70.0:
        s += 8.0
    elif rsi is not None and (rsi > 80.0 or rsi < 30.0):
        s -= 6.0
    if (_n(feat, "di_spread", 0.0) or 0.0) > 0:
        s += 8.0
    adx = _n(feat, "adx")
    if adx is not None and adx >= 18.0:
        s += 8.0
    if (_n(feat, "momentum_accel", 0.0) or 0.0) > 0:
        s += 8.0
    if (_n(feat, "macd_hist_15m", 0.0) or 0.0) > 0:
        s += 6.0
    if (_n(feat, "rsi_slope3_15m", 0.0) or 0.0) > 0:
        s += 6.0
    if feat.get("above_avwap") is True:
        s += 5.0
    return clamp(s)


def breakout_factor(feat: dict[str, Any], stage: SetupStage, cfg: Config) -> float:
    rvol = _n(feat, "rvol", 0.0) or 0.0
    close_loc = _n(feat, "close_location", 0.0) or 0.0
    upper_wick = _n(feat, "upper_wick_ratio", 0.0) or 0.0
    headroom = _n(feat, "headroom_pct")
    touches = _n(feat, "prior_resistance_touches", 1.0) or 1.0
    margin_atr = _n(feat, "breakout_margin_atr")
    dist_atr = _n(feat, "distance_to_resistance_atr")
    ratio = _n(feat, "range_contraction_ratio_4h", 1.0) or 1.0
    s = 25.0
    if stage == SetupStage.CONFIRMED_BREAKOUT:
        s = 55.0
        s += 15.0 if rvol >= cfg.num("strategy.min_rvol_breakout") else 0.0
        s += 10.0 if rvol >= 2.0 else 0.0
        s += 8.0 if close_loc >= cfg.num("strategy.min_breakout_close_location") else 0.0
        s += 8.0 if touches >= 2 else 0.0
        if headroom is not None and headroom >= cfg.num("strategy.min_breakout_headroom_pct"):
            s += 6.0
        elif headroom is not None and headroom < cfg.num("strategy.min_breakout_headroom_pct"):
            s -= 10.0
        if upper_wick > 0.35:
            s -= 10.0
        if margin_atr is not None and margin_atr > 1.5:
            s -= 8.0
        if feat.get("bias_4h") != "BEAR":
            s += 6.0
        if (_n(feat, "rs_btc_72", 0.0) or 0.0) > 0:
            s += 6.0
        if (_n(feat, "cmf", 0.0) or 0.0) > 0:
            s += 5.0
    elif stage == SetupStage.PRE_BREAKOUT:
        s = 40.0
        if dist_atr is not None:
            s += 20.0 if dist_atr <= 1.0 else (12.0 if dist_atr <= 2.0 else 4.0)
        if ratio <= 0.95:
            s += 10.0
        if (_n(feat, "rvol_4h", 0.0) or 0.0) >= 1.0:
            s += 10.0
        if (_n(feat, "rvol", 0.0) or 0.0) >= 1.0:
            s += 5.0
        if (_n(feat, "cmf", 0.0) or 0.0) > 0:
            s += 5.0
        if headroom is not None and headroom >= cfg.num("strategy.min_headroom_pct"):
            s += 5.0
    elif stage == SetupStage.EARLY_REVERSAL:
        s = 40.0
        if bool((_ctx(feat, "4h").get("structure") or {}).get("choch_up")):
            s += 15.0
        if (_n(feat, "cmf", 0.0) or 0.0) > 0:
            s += 10.0
        if bool((_ctx(feat, "4h").get("structure") or {}).get("hl")):
            s += 10.0
        if rvol >= 1.0:
            s += 10.0
        if feat.get("bias_4h") == "BULL":
            s += 10.0
        if (_n(feat, "rs_btc_72", 0.0) or 0.0) > 0:
            s += 5.0
    elif stage == SetupStage.EARLY_ACCUMULATION:
        s = 35.0
        if ratio <= cfg.num("strategy.range_contraction_ratio"):
            s += 10.0
        if (_n(feat, "volume_dryup_ratio_4h", 1.0) or 1.0) <= cfg.num("strategy.volume_dryup_ratio"):
            s += 10.0
        s += min(15.0, (_n(feat, "absorption_score_4h", 0.0) or 0.0) / 0.6 * 15.0)
        if feat.get("sweep_4h") is not None:
            s += 10.0
        if (_n(feat, "cmf", 0.0) or 0.0) > 0:
            s += 10.0
        if (_n(feat, "rs_btc_72", 0.0) or 0.0) > 0:
            s += 10.0
    return clamp(s)


def risk_reward_factor(feat: dict[str, Any], plan: TradePlan | None, stage: SetupStage, cfg: Config) -> float:
    if plan is None or stage in (SetupStage.NO_SETUP, SetupStage.LATE_EXTENSION, SetupStage.PUMP_RISK):
        return 0.0
    rr = plan.rr_net_tp1
    s = clamp(15.0 + 35.0 * rr)
    atr = max(float(feat.get("atr") or plan.entry * 0.01), plan.entry * 1e-6)
    stop_atr = plan.stop_distance / atr
    if stop_atr > cfg.num("risk.stop_atr_max") * 0.95:
        s -= 8.0
    ema_fast = _ctx(feat, "1h").get("ema_fast")
    if ema_fast is not None and plan.entry > float(ema_fast) + 2.0 * atr:
        s -= 10.0
    return clamp(s)


def regime_factor(feat: dict[str, Any], stage: SetupStage, regime: MarketRegime) -> float:
    matrix = {
        MarketRegime.STRONG_BULL: {SetupStage.CONFIRMED_BREAKOUT: 90, SetupStage.EARLY_REVERSAL: 80,
                                   SetupStage.PRE_BREAKOUT: 80, SetupStage.EARLY_ACCUMULATION: 65},
        MarketRegime.BULL: {SetupStage.CONFIRMED_BREAKOUT: 85, SetupStage.EARLY_REVERSAL: 80,
                            SetupStage.PRE_BREAKOUT: 80, SetupStage.EARLY_ACCUMULATION: 70},
        MarketRegime.SIDEWAYS: {SetupStage.CONFIRMED_BREAKOUT: 55, SetupStage.EARLY_REVERSAL: 70,
                                SetupStage.PRE_BREAKOUT: 75, SetupStage.EARLY_ACCUMULATION: 85},
        MarketRegime.BEAR: {SetupStage.CONFIRMED_BREAKOUT: 35, SetupStage.EARLY_REVERSAL: 65,
                            SetupStage.PRE_BREAKOUT: 55, SetupStage.EARLY_ACCUMULATION: 75},
        MarketRegime.STRONG_BEAR: {SetupStage.CONFIRMED_BREAKOUT: 15, SetupStage.EARLY_REVERSAL: 45,
                                   SetupStage.PRE_BREAKOUT: 30, SetupStage.EARLY_ACCUMULATION: 55},
    }
    base = matrix.get(regime, {}).get(stage, 30.0)
    rs72 = _n(feat, "rs_btc_72")
    if regime in (MarketRegime.BEAR, MarketRegime.STRONG_BEAR) and rs72 is not None:
        base += 10.0 if rs72 > 3.0 else (-10.0 if rs72 < 0.0 else 0.0)
    return clamp(base)


def score_signal(feat: dict[str, Any], stage: SetupStage, plan: TradePlan | None,
                 regime: MarketRegime, cfg: Config) -> ScoreBreakdown:
    factors = {
        "structure": structure_factor(feat),
        "accumulation": accumulation_factor(feat),
        "volume": volume_factor(feat),
        "relative_strength": relative_strength_factor(feat),
        "liquidity": liquidity_factor(feat, cfg),
        "momentum": momentum_factor(feat),
        "breakout_quality": breakout_factor(feat, stage, cfg),
        "risk_reward": risk_reward_factor(feat, plan, stage, cfg),
        "regime": regime_factor(feat, stage, regime),
    }
    base = cfg.get("scoring.base_weights")
    profiles = cfg.get("scoring.regime_profiles")
    profile = profiles.get(regime.value, profiles.get("UNKNOWN", {}))
    mult = profile.get("weight_multipliers", {})
    weights = {k: float(base[k]) * float(mult.get(k, 1.0)) for k in base}
    total_w = sum(weights.values())
    weights = {k: v / total_w for k, v in weights.items()}
    raw = sum(factors[k] * weights[k] for k in factors)

    penalties = 0.0
    pen_cfg = cfg.get("scoring.penalties", {})
    align = feat.get("alignment") or {}
    if align.get("conflict"):
        penalties += float(pen_cfg.get("timeframe_conflict", 4.0))
    runup = _n(feat, "runup_from_swing_pct")
    if runup is not None and runup > cfg.num("strategy.max_runup_from_swing_pct") * cfg.num("strategy.runup_late_ratio"):
        penalties += float(pen_cfg.get("overextension", 6.0))
    if not feat.get("has_15m") or not feat.get("has_1d"):
        penalties += float(pen_cfg.get("missing_context", 3.0))

    # Evidence families prevent correlated indicators from being counted as independent proof.
    families = {
        "trend_structure": factors["structure"],
        "demand_base": factors["accumulation"],
        "volume_flow": factors["volume"],
        "relative_strength": factors["relative_strength"],
        "trigger": max(factors["momentum"], factors["breakout_quality"]),
        "risk_regime": min(factors["risk_reward"], factors["regime"]),
    }
    evidence = sum(1 for v in families.values() if v >= 50.0)
    above50 = sum(1 for v in factors.values() if v >= 50.0)
    final = clamp(raw - penalties)
    caps: list[str] = []
    if evidence <= 2:
        cap = float(cfg.get("scoring.score_cap_families_2", 60.0))
        if final > cap:
            final = cap
            caps.append(f"capped at {cap:.0f}: only {evidence} evidence families >= 50")
    elif evidence == 3:
        cap = float(cfg.get("scoring.score_cap_families_3", 76.0))
        if final > cap:
            final = cap
            caps.append(f"capped at {cap:.0f}: only 3 evidence families >= 50")
    return ScoreBreakdown(
        factors={k: round(v, 2) for k, v in factors.items()},
        weights_used={k: round(v, 4) for k, v in weights.items()},
        raw=round(raw, 2), penalties=round(penalties, 2), final=round(final, 2),
        evidence_families=evidence, factors_above_50=above50, caps_applied=caps,
    )
