"""Final setup classification, hard gates, grades, and actions."""

from __future__ import annotations

from typing import Any

from scanner.config import Config
from scanner.models import Action, Grade, MarketRegime, ScoreBreakdown, SetupStage, SignalDecision
from scanner.risk import build_trade_plan
from scanner.scoring import score_signal
from scanner.strategy import classify_stage, timeframe_alignment

FACTOR_LABELS = {
    "structure": "Market structure", "accumulation": "Accumulation/base evidence",
    "volume": "Volume and flow", "relative_strength": "Relative strength",
    "liquidity": "Liquidity", "momentum": "Momentum", "breakout_quality": "Breakout/setup quality",
    "risk_reward": "Risk/reward", "regime": "Market regime fit",
}


def _provisional_grade(score: float, cfg: Config) -> Grade:
    grades = cfg.get("scoring.grades")
    if score >= float(grades["A"]):
        return Grade.A
    if score >= float(grades["B"]):
        return Grade.B
    if score >= float(grades["C"]):
        return Grade.C
    if score >= float(grades["watchlist"]):
        return Grade.WATCHLIST
    return Grade.NO_TRADE


def _liquidity_gates(feat: dict[str, Any], cfg: Config) -> list[str]:
    failures: list[str] = []
    liq = feat.get("liquidity")
    is_live = feat.get("source") == "live"
    if not liq:
        if is_live and cfg.boolean("strategy.require_live_orderbook_for_buy"):
            return ["Order book unavailable; liquidity cannot be confirmed"]
        return ["Liquidity data unavailable"]
    source = liq.get("source")
    if is_live and cfg.boolean("strategy.require_live_orderbook_for_buy") and source != "orderbook":
        failures.append("Live order book required for a buy signal")
    max_spread = cfg.num("strategy.max_spread_pct_signal")
    if float(liq.get("spread_pct", 999.0)) > max_spread:
        failures.append(f"Spread {float(liq.get('spread_pct', 999.0)):.3f}% > {max_spread:.3f}%")
    if float(liq.get("depth_min_usd", 0.0)) < cfg.num("strategy.min_depth_usd"):
        failures.append(f"Depth ${float(liq.get('depth_min_usd', 0.0)):,.0f} < ${cfg.num('strategy.min_depth_usd'):,.0f}")
    if float(liq.get("est_slippage_pct", 999.0)) > cfg.num("strategy.max_est_slippage_pct"):
        failures.append(f"Estimated slippage {float(liq.get('est_slippage_pct', 999.0)):.3f}% > {cfg.num('strategy.max_est_slippage_pct'):.3f}%")
    if source == "orderbook" and liq.get("full_fill") is False:
        failures.append("Order book cannot fill the probe notional")
    return failures


def _alignment_gates(feat: dict[str, Any], stage: SetupStage, cfg: Config) -> list[str]:
    failures: list[str] = []
    if not cfg.boolean("strategy.require_htf_alignment_for_buy"):
        return failures
    align = feat.get("alignment") or {}
    if not feat.get("has_15m"):
        failures.append("15m confirmation is unavailable")
    if align.get("conflict"):
        failures.append("Timeframe conflict between 4h and 1h/15m direction")
    b1d, b4, b1, b15 = feat.get("bias_1d"), feat.get("bias_4h"), feat.get("bias_1h"), feat.get("bias_15m")
    if stage == SetupStage.CONFIRMED_BREAKOUT:
        if b1d == "BEAR":
            failures.append("1D context is bearish; breakout is counter-trend")
        if b4 == "BEAR":
            failures.append("4H context is bearish; breakout lacks higher-timeframe support")
        if b1 == "BEAR":
            failures.append("1H trigger direction is bearish")
        if b15 == "BEAR":
            failures.append("15m confirmation is bearish")
    elif stage == SetupStage.EARLY_REVERSAL:
        if b4 == "BEAR":
            failures.append("4H structure is still bearish")
        if b1 == "BEAR":
            failures.append("1H structure is bearish")
        if b15 == "BEAR":
            failures.append("15m confirmation is bearish")
        c4 = _ctx(feat, "4h").get("structure") or {}
        if not (b4 == "BULL" or c4.get("choch_up") or c4.get("hl")):
            failures.append("4H reversal evidence is insufficient")
    elif stage == SetupStage.PRE_BREAKOUT:
        if b4 == "BEAR":
            failures.append("4H context is bearish for a pre-breakout setup")
        if b1 == "BEAR":
            failures.append("1H direction is bearish")
        if b15 == "BEAR":
            failures.append("15m timing is bearish")
    elif stage == SetupStage.EARLY_ACCUMULATION:
        if b1 == "BEAR":
            failures.append("1H direction is still bearish")
        if b15 == "BEAR":
            failures.append("15m timing is bearish")
    return failures


def _ctx(feat: dict[str, Any], tf: str) -> dict[str, Any]:
    return (feat.get("tf") or {}).get(tf) or {}


def evaluate_setup(feat: dict[str, Any], regime: MarketRegime, cfg: Config, *,
                   symbol: str = "", regime_detail: dict[str, Any] | None = None) -> SignalDecision:
    if not feat.get("valid"):
        empty = ScoreBreakdown()
        return SignalDecision(
            symbol=symbol or str(feat.get("symbol", "")), stage=SetupStage.NO_SETUP, grade=Grade.NO_TRADE,
            action=Action.NO_TRADE, score=empty, plan=None, regime=regime,
            reasons=["Invalid or insufficient data"], weaknesses=["Invalid or insufficient candle data"],
        )

    feat["alignment"] = timeframe_alignment(feat)
    stage, stage_reasons = classify_stage(feat, cfg)
    plan = build_trade_plan(feat, cfg) if stage not in (
        SetupStage.NO_SETUP, SetupStage.LATE_EXTENSION, SetupStage.PUMP_RISK) else None
    score = score_signal(feat, stage, plan, regime, cfg)
    provisional = _provisional_grade(score.final, cfg)
    reasons = list(stage_reasons)
    failures: list[str] = []

    profiles = cfg.get("scoring.regime_profiles")
    profile = profiles.get(regime.value, profiles.get("UNKNOWN", {}))
    grades = cfg.get("scoring.grades")
    buy_min = float(grades["B"]) + float(profile.get("min_buy_score_add", 0.0))

    valid_stage = stage in (SetupStage.EARLY_ACCUMULATION, SetupStage.EARLY_REVERSAL,
                            SetupStage.PRE_BREAKOUT, SetupStage.CONFIRMED_BREAKOUT)
    if not valid_stage:
        action = Action.NO_TRADE
        grade = Grade.NO_TRADE
        reasons.append("NO SETUP = NO SIGNAL")
    else:
        # Hard gates. Any failure blocks a confirmed buy; the setup may remain watchlist.
        if not feat.get("has_1d") or not feat.get("has_4h"):
            failures.append("1D and 4H closed context are required")
        if provisional not in (Grade.A, Grade.B) or score.final < buy_min:
            failures.append(f"Score {score.final:.1f} is below the buy threshold {buy_min:.1f} in {regime.value} regime")
        if score.evidence_families < cfg.integer("scoring.min_evidence_families_buy"):
            failures.append(f"Only {score.evidence_families} independent evidence families >= 50")
        if score.factors_above_50 < cfg.integer("scoring.min_factors_above_50_buy"):
            failures.append(f"Only {score.factors_above_50} factors >= 50")
        if plan is None:
            failures.append("No valid trade plan / invalidation level")
        else:
            min_rr = cfg.num("risk.min_rr_net_buy") + float(profile.get("min_rr_net_add", 0.0))
            if provisional == Grade.A:
                min_rr = max(min_rr, cfg.num("risk.min_rr_net_a"))
            if plan.rr_net_tp1 < min_rr:
                failures.append(f"Net RR {plan.rr_net_tp1:.2f} < required {min_rr:.2f}")
        if not feat.get("rs_valid"):
            failures.append("Relative strength vs BTC/ETH is unavailable")
        req_rs = float(profile.get("require_rs_above", -100.0))
        if req_rs > -100.0:
            primary_rs = feat.get("rs_btc_72") if feat.get("rs_btc_72") is not None else feat.get("rs_btc_24")
            if primary_rs is None or float(primary_rs) < req_rs:
                failures.append(f"Relative strength vs BTC ({primary_rs}) < required {req_rs:.1f} in {regime.value}")
        failures.extend(_liquidity_gates(feat, cfg))
        failures.extend(_alignment_gates(feat, stage, cfg))
        if stage == SetupStage.CONFIRMED_BREAKOUT:
            headroom = feat.get("headroom_pct")
            if headroom is not None and float(headroom) < cfg.num("strategy.min_breakout_headroom_pct"):
                failures.append(f"Headroom to next resistance {float(headroom):.2f}% < {cfg.num('strategy.min_breakout_headroom_pct'):.2f}%")
            if feat.get("has_5m") and feat.get("bias_5m") == "BEAR":
                reasons.append("Optional 5m timing is bearish; breakout needs quick follow-through")

        if not failures and provisional in (Grade.A, Grade.B):
            action = Action.BUY
            grade = provisional
            reasons.append(f"All hard gates passed; net RR {plan.rr_net_tp1:.2f} after fees and slippage")
        else:
            action = Action.WATCHLIST
            watch_threshold = float(grades["watchlist"])
            if provisional in (Grade.A, Grade.B):
                grade = Grade.WATCHLIST
            elif provisional in (Grade.C, Grade.WATCHLIST):
                grade = provisional
                if score.final < watch_threshold:
                    grade = Grade.WATCHLIST
            else:
                grade = Grade.NO_TRADE
            if grade == Grade.NO_TRADE or score.final < watch_threshold:
                action = Action.NO_TRADE
                grade = Grade.NO_TRADE
                reasons.append(f"Score {score.final:.1f} below watchlist threshold {watch_threshold:.1f}")
            else:
                reasons.append("Valid setup on watchlist only; confirmation gates are not all satisfied")

    # Strengths and weaknesses are derived from factor scores and failed gates.
    ordered = sorted(score.factors.items(), key=lambda kv: kv[1], reverse=True)
    strengths = [f"{FACTOR_LABELS.get(k, k)} ({v:.0f}/100)" for k, v in ordered if v >= 65][:3]
    weaknesses = [f"{FACTOR_LABELS.get(k, k)} ({v:.0f}/100)" for k, v in reversed(ordered) if v < 45][:3]
    weaknesses.extend(failures[:4])
    if not strengths and action != Action.NO_TRADE:
        strengths = [f"{FACTOR_LABELS.get(k, k)} ({v:.0f}/100)" for k, v in ordered[:2]]
    if score.caps_applied:
        weaknesses.extend(score.caps_applied)
    if not weaknesses and action != Action.BUY:
        weaknesses = ["Evidence is not strong enough across independent factors"]

    meta = {
        "provisional_grade": provisional.value, "regime_detail": regime_detail or {},
        "buy_threshold": round(buy_min, 2), "alignment": feat.get("alignment"),
        "stage_reasons": stage_reasons,
    }
    return SignalDecision(
        symbol=symbol or str(feat.get("symbol", "")), stage=stage, grade=grade, action=action,
        score=score, plan=plan, regime=regime, reasons=reasons, strengths=strengths,
        weaknesses=[w for w in weaknesses if w][:8], hard_gate_failures=failures,
        timeframe_alignment=feat.get("alignment") or {}, metadata=meta,
    )
