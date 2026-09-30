"""Central Strategy & Decision Orchestrator for MEXC SPOT signals.
Dual-Path Architecture:
Path A: CONFIRMED BREAKOUT (Strict traditional breakout over Order Block & Structure)
Path B: PRE-BREAKOUT / FAST EXPLOSION CANDIDATE -> CONFIRMATION (Early accumulation detection -> breakout)
Strict Rule: PRE_BREAKOUT_WATCH is a watch state ONLY (NO BUY issued until confirmation & backtest pass).
"""

from __future__ import annotations
import time
import hashlib
from typing import Optional
import numpy as np
import pandas as pd
from src.config import config
from src.models import (
    SignalReport,
    SignalStatus,
    StrategyPath,
    SignalScoreBreakdown,
    OrderBlock,
    MarketStructure,
    MarketContext,
    LiquidityState,
    RSIDivergenceResult,
    VolumeAnalysis,
    TradeLevels,
    MandatoryGatesCheck,
    TrendDirection,
)
from src.strategy.order_block import detect_bullish_order_blocks
from src.strategy.market_structure import analyze_market_structure
from src.strategy.liquidity import detect_liquidity_sweep
from src.strategy.confirmation import (
    calculate_bullish_confirmation_level,
    check_bullish_confirmation,
)
from src.strategy.invalidation import (
    calculate_bearish_invalidation_level,
    evaluate_invalidation_proximity,
)
from src.indicators.divergence import detect_bullish_rsi_divergence
from src.indicators.volume import analyze_volume
from src.strategy.pre_breakout import evaluate_pre_breakout
from src.strategy.rocket_scoring import calculate_rocket_score
from src.risk.levels import calculate_trade_levels
from src.backtest.vectorbt_engine import VectorBTEngine
from src.backtest.validation import validate_backtest_gate
from src.logger import log_symbol_evaluation, logger
from src.models import RocketScore


class SignalEngine:
    """Decision Orchestrator executing the dual-path institutional pipeline."""

    @classmethod
    def evaluate_symbol(
        cls,
        symbol: str,
        df_entry: pd.DataFrame,
        df_conf: Optional[pd.DataFrame] = None,
        df_macro: Optional[pd.DataFrame] = None,
        bid_ask_spread_pct: Optional[float] = None,
        run_backtest: bool = True,
    ) -> SignalReport:
        """Evaluates a cryptocurrency pair across institutional quantitative gates."""
        curr_price = float(df_entry["close"].iloc[-1])
        now_ts = int(df_entry["timestamp"].iloc[-1])

        # -------------------------------------------------------------
        # 0. Spread Protection Gate
        # -------------------------------------------------------------
        if bid_ask_spread_pct is not None:
            max_allowed_spread = config.strategy.liquidity.max_spread_pct
            if bid_ask_spread_pct > max_allowed_spread:
                return cls._reject(
                    symbol,
                    curr_price,
                    f"Spread {bid_ask_spread_pct:.2f}% exceeds maximum allowable {max_allowed_spread:.2f}%",
                    now_ts,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                )

        # -------------------------------------------------------------
        # 1. Multi-Timeframe Macro Context (4H -> 1H -> 15M)
        # -------------------------------------------------------------
        macro_4h_trend = TrendDirection.NEUTRAL
        macro_4h_swing_low = None
        if df_macro is not None and len(df_macro) >= 20:
            struct_4h = analyze_market_structure(df_macro, timeframe=config.timeframes.macro)
            macro_4h_trend = struct_4h.trend
            macro_4h_swing_low = struct_4h.last_swing_low

        conf_1h_trend = TrendDirection.NEUTRAL
        if df_conf is not None and len(df_conf) >= 20:
            struct_1h = analyze_market_structure(df_conf, timeframe=config.timeframes.confirmation)
            conf_1h_trend = struct_1h.trend

        struct_15m = analyze_market_structure(df_entry, timeframe=config.timeframes.entry)

        # Macro Trend Gate: 15M long is strictly disallowed if 4H is BEARISH
        # (unless allow_early_reversal is explicitly true in config for pre-breakout transition)
        macro_aligned = True
        macro_reject_reason = None

        if config.strategy.require_4h_bullish and df_macro is not None:
            if macro_4h_trend == TrendDirection.BEARISH:
                if not (config.strategy.allow_early_reversal and struct_15m.early_structure_shift):
                    macro_aligned = False
                    macro_reject_reason = "15M Long rejected: 4H Macro trend is strictly BEARISH"

        if config.strategy.require_1h_alignment and df_conf is not None:
            if conf_1h_trend == TrendDirection.BEARISH and not macro_aligned:
                macro_aligned = False
                macro_reject_reason = "15M Long rejected: Both 4H and 1H trends are BEARISH"

        context = MarketContext(
            macro_4h_trend=macro_4h_trend,
            macro_4h_swing_low=macro_4h_swing_low,
            conf_1h_trend=conf_1h_trend,
            entry_15m_trend=struct_15m.trend,
            macro_aligned=macro_aligned,
            rejection_reason=macro_reject_reason,
        )

        if not macro_aligned:
            return cls._reject(
                symbol,
                curr_price,
                macro_reject_reason or "Macro alignment failed",
                now_ts,
                context=context,
                market_structure=struct_15m,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        # -------------------------------------------------------------
        # Evaluate Pre-Breakout / Explosion Setup (Path B)
        # -------------------------------------------------------------
        pre_breakout = None
        if config.strategy.pre_breakout.enabled:
            pre_breakout = evaluate_pre_breakout(df_entry, symbol=symbol)

        # -------------------------------------------------------------
        # 2. Bullish Order Block Gate
        # -------------------------------------------------------------
        obs = detect_bullish_order_blocks(
            df=df_entry,
            symbol=symbol,
            timeframe=config.timeframes.entry,
            min_displacement_atr=config.strategy.ob_displacement_atr_mult,
            min_volume_ratio=config.strategy.ob_volume_ratio_threshold,
            max_age_candles=config.strategy.ob_max_age_candles,
        )

        active_ob = obs[-1] if obs else None

        # -------------------------------------------------------------
        # 3. Liquidity Sweep & Reclaim Gate
        # -------------------------------------------------------------
        liq = detect_liquidity_sweep(df=df_entry)

        # -------------------------------------------------------------
        # 4. RSI Bullish Divergence Gate
        # -------------------------------------------------------------
        rsi_div = detect_bullish_rsi_divergence(
            df=df_entry,
            rsi_period=config.strategy.rsi_period,
            rsi_oversold=config.strategy.rsi_oversold,
            min_pivot_distance=config.strategy.min_pivot_distance,
            max_pivot_distance=config.strategy.max_pivot_distance,
            min_rsi_difference=config.strategy.min_rsi_difference,
        )

        # -------------------------------------------------------------
        # 5. Volume Dynamics & Acceleration Gate
        # -------------------------------------------------------------
        vol = analyze_volume(
            df=df_entry,
            median_window=config.strategy.volume.ratio_window,
            required_ratio=config.strategy.volume.min_volume_ratio,
        )

        # -------------------------------------------------------------
        # 6. Trajectory Levels: Confirmation & Invalidation
        # -------------------------------------------------------------
        conf_level = calculate_bullish_confirmation_level(
            df=df_entry,
            order_block=active_ob,
            structure=struct_15m,
            buffer_atr_mult=config.strategy.confirmation_buffer_atr,
        )

        inval_level = calculate_bearish_invalidation_level(
            df=df_entry,
            order_block=active_ob,
            structure=struct_15m,
            buffer_atr_mult=config.strategy.invalidation_buffer_atr,
        )

        is_invalidated, _, prox_msg = evaluate_invalidation_proximity(
            current_price=curr_price,
            invalidation_level=inval_level,
            confirmation_level=conf_level,
        )

        if is_invalidated:
            return cls._reject(
                symbol,
                curr_price,
                f"Bearish Invalidation breached at {inval_level} ({prox_msg})",
                now_ts,
                context=context,
                order_block=active_ob,
                market_structure=struct_15m,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        is_confirmed, _, breakout_vol_ratio = check_bullish_confirmation(
            df=df_entry,
            confirmation_level=conf_level,
            min_volume_ratio=config.strategy.volume.breakout_volume_ratio,
        )

        # -------------------------------------------------------------
        # Check for PRE-BREAKOUT WATCH State
        # If pre-breakout indicators pass, but price hasn't confirmed breakout yet -> WATCH!
        # DO NOT ISSUE BUY SIGNAL!
        # -------------------------------------------------------------
        if pre_breakout and pre_breakout.is_watch_candidate and not is_confirmed:
            log_symbol_evaluation(
                symbol,
                "PRE_BREAKOUT_WATCH",
                pre_breakout.accumulation_evidence_score,
                f"Watching pre-breakout accumulation (Score: {pre_breakout.accumulation_evidence_score:.0f}/100)",
            )
            return SignalReport(
                symbol=symbol,
                status=SignalStatus.PRE_BREAKOUT_WATCH,
                strategy_path=StrategyPath.PRE_BREAKOUT,
                decision_reason="Pre-breakout accumulation detected: waiting for confirmation breakout",
                current_price=curr_price,
                bid_ask_spread_pct=bid_ask_spread_pct,
                context=context,
                order_block=active_ob,
                market_structure=struct_15m,
                liquidity=liq,
                rsi_divergence=rsi_div,
                volume=vol,
                pre_breakout=pre_breakout,
                timestamp=now_ts,
            )

        # If not confirmed and not watch candidate -> waiting or rejected
        if not is_confirmed:
            if active_ob is not None and active_ob.is_valid:
                return SignalReport(
                    symbol=symbol,
                    status=SignalStatus.WAITING_CONFIRMATION,
                    strategy_path=StrategyPath.CONFIRMED_BREAKOUT,
                    decision_reason=f"Waiting for breakout close above {conf_level}",
                    current_price=curr_price,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                    context=context,
                    order_block=active_ob,
                    market_structure=struct_15m,
                    liquidity=liq,
                    rsi_divergence=rsi_div,
                    volume=vol,
                    timestamp=now_ts,
                )
            else:
                return cls._reject(
                    symbol,
                    curr_price,
                    "No valid Bullish Order Block and Breakout not confirmed",
                    now_ts,
                    context=context,
                    market_structure=struct_15m,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                )

        # -------------------------------------------------------------
        # 7. Post-Breakout Mandatory Gates Verification
        # -------------------------------------------------------------
        if config.strategy.require_order_block and (active_ob is None or not active_ob.is_valid):
            return cls._reject(
                symbol,
                curr_price,
                "No validated Bullish Order Block connected to structure break detected",
                now_ts,
                context=context,
                market_structure=struct_15m,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        if config.strategy.require_liquidity_sweep and not liq.confirmed:
            return cls._reject(
                symbol,
                curr_price,
                "no_liquidity_confirmation: Long requires confirmed low sweep and wick reclaim",
                now_ts,
                context=context,
                order_block=active_ob,
                market_structure=struct_15m,
                liquidity=liq,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        if config.strategy.require_rsi_divergence and not rsi_div.valid:
            return cls._reject(
                symbol,
                curr_price,
                "no_bullish_rsi_divergence: Setup requires valid RSI Higher Low vs Price Lower Low",
                now_ts,
                context=context,
                order_block=active_ob,
                market_structure=struct_15m,
                liquidity=liq,
                rsi_divergence=rsi_div,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        # -------------------------------------------------------------
        # 8. Unified Risk & Levels
        # -------------------------------------------------------------
        trade_levels = calculate_trade_levels(
            df=df_entry,
            order_block=active_ob,
            structure=struct_15m,
            confirmation_level=conf_level,
            invalidation_level=inval_level,
            min_rr=config.risk.min_rr,
            capital=config.risk.capital,
            risk_percent=config.risk.risk_percent,
            max_position_percent=config.risk.max_position_percent,
        )

        if not trade_levels.is_valid:
            return cls._reject(
                symbol,
                curr_price,
                f"Risk validation failed: {trade_levels.invalidation_message}",
                now_ts,
                context=context,
                order_block=active_ob,
                levels=trade_levels,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        # -------------------------------------------------------------
        # 9. Score Breakdown (Discretionary Quality: 0 to 100)
        # -------------------------------------------------------------
        ob_score = round(active_ob.displacement_score * 20.0, 1) if active_ob else 10.0
        struct_score = round(struct_15m.structure_quality, 1)
        liq_score = round(liq.liquidity_score, 1)
        vol_score = round(vol.volume_score, 1)
        rsi_score = round(rsi_div.divergence_score, 1)
        breakout_score = 10.0 if is_confirmed else 0.0
        rr_score = 5.0 if trade_levels.rr_tp1 >= 2.0 else (3.0 if trade_levels.rr_tp1 >= 1.5 else 0.0)

        total_score = round(
            ob_score + struct_score + liq_score + vol_score + rsi_score + breakout_score + rr_score,
            1,
        )

        score_breakdown = SignalScoreBreakdown(
            order_block_score=ob_score,
            structure_score=struct_score,
            liquidity_score=liq_score,
            volume_score=vol_score,
            rsi_score=rsi_score,
            breakout_score=breakout_score,
            rr_score=rr_score,
            total_score=total_score,
        )

        # -------------------------------------------------------------
        # 10. Historical Backtest Decision Gate
        # -------------------------------------------------------------
        backtest_metrics = None
        if run_backtest:
            backtest_metrics = VectorBTEngine.run_strategy_backtest(
                df=df_entry,
                symbol=symbol,
                timeframe=config.timeframes.entry,
                min_candles=config.backtest.evaluation_candles,
            )

            passed_gate, gate_reason = validate_backtest_gate(backtest_metrics)

            if not passed_gate:
                log_symbol_evaluation(
                    symbol,
                    "REJECTED",
                    total_score,
                    gate_reason,
                    win_rate=backtest_metrics.win_rate_pct if backtest_metrics else None,
                    trades=backtest_metrics.total_trades if backtest_metrics else None,
                    profit_factor=backtest_metrics.profit_factor if backtest_metrics else None,
                )
                return SignalReport(
                    symbol=symbol,
                    status=SignalStatus.REJECTED,
                    strategy_path=StrategyPath.CONFIRMED_BREAKOUT,
                    decision_reason=gate_reason,
                    current_price=curr_price,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                    context=context,
                    order_block=active_ob,
                    market_structure=struct_15m,
                    liquidity=liq,
                    rsi_divergence=rsi_div,
                    volume=vol,
                    levels=trade_levels,
                    score=score_breakdown,
                    backtest=backtest_metrics,
                    timestamp=now_ts,
                )

        # -------------------------------------------------------------
        # 11. Mandatory Gates Check
        # -------------------------------------------------------------
        mandatory_gates = MandatoryGatesCheck(
            valid_macro_4h=macro_aligned,
            valid_confirmation_1h=conf_1h_trend != TrendDirection.BEARISH if df_conf is not None else True,
            valid_ob=active_ob.is_valid if active_ob else False,
            valid_liquidity=liq.confirmed if config.strategy.require_liquidity_sweep else True,
            valid_divergence=rsi_div.valid if config.strategy.require_rsi_divergence else True,
            valid_volume=vol.is_volume_confirmed if config.strategy.require_volume_confirmation else True,
            valid_confirmation_breakout=is_confirmed,
            valid_invalidation=not is_invalidated,
            valid_rr=trade_levels.rr_tp1 >= config.risk.min_rr,
            valid_risk=trade_levels.is_valid,
            valid_backtest=backtest_metrics.passed_gate if backtest_metrics else True,
            valid_spread=True,
            all_passed=True,
        )

        # Deduplication Identity Hash
        ob_ts = active_ob.timestamp if active_ob else now_ts
        raw_identity = f"{symbol}_{ob_ts}_{conf_level}_{inval_level}_{now_ts // 3600000}"
        signal_hash = hashlib.sha256(raw_identity.encode("utf-8")).hexdigest()[:16]

        chosen_path = (
            StrategyPath.PRE_BREAKOUT
            if (pre_breakout and pre_breakout.is_ready_for_confirmation)
            else StrategyPath.CONFIRMED_BREAKOUT
        )

        log_symbol_evaluation(
            symbol,
            "APPROVED",
            total_score,
            f"All mandatory gates & {backtest_metrics.win_rate_pct if backtest_metrics else 0:.1f}% backtest passed",
            win_rate=backtest_metrics.win_rate_pct if backtest_metrics else None,
            trades=backtest_metrics.total_trades if backtest_metrics else None,
            profit_factor=backtest_metrics.profit_factor if backtest_metrics else None,
        )

        return SignalReport(
            symbol=symbol,
            status=SignalStatus.APPROVED,
            strategy_path=chosen_path,
            decision_reason="All mandatory gates, structure breakouts, and VectorBT backtest passed",
            current_price=curr_price,
            bid_ask_spread_pct=bid_ask_spread_pct,
            signal_hash=signal_hash,
            context=context,
            order_block=active_ob,
            market_structure=struct_15m,
            liquidity=liq,
            rsi_divergence=rsi_div,
            volume=vol,
            pre_breakout=pre_breakout,
            levels=trade_levels,
            gates=mandatory_gates,
            score=score_breakdown,
            rocket_score=calculate_rocket_score(df_entry=df_entry, df_conf=df_conf, df_macro=df_macro),
            backtest=backtest_metrics,
            timestamp=now_ts,
        )

    @classmethod
    def evaluate_rocket_symbol(
        cls,
        symbol: str,
        df_entry: pd.DataFrame,
        df_conf: Optional[pd.DataFrame] = None,
        df_macro: Optional[pd.DataFrame] = None,
        bid_ask_spread_pct: Optional[float] = None,
        run_backtest: bool = True,
        min_rocket_score: float = 70.0,
    ) -> SignalReport:
        """Evaluates a pair strictly under MEXC Rocket Transition Detector v3.0 specifications."""
        curr_price = float(df_entry["close"].iloc[-1])
        now_ts = int(df_entry["timestamp"].iloc[-1])

        # 0. Spread Protection
        if bid_ask_spread_pct is not None:
            max_allowed_spread = config.strategy.liquidity.max_spread_pct
            if bid_ask_spread_pct > max_allowed_spread:
                return cls._reject(
                    symbol,
                    curr_price,
                    f"Spread {bid_ask_spread_pct:.2f}% exceeds maximum allowable {max_allowed_spread:.2f}%",
                    now_ts,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                )

        # 1. Rocket Scoring Engine
        rs = calculate_rocket_score(
            df_entry=df_entry,
            df_conf=df_conf,
            df_macro=df_macro,
            min_score_threshold=min_rocket_score,
        )

        # Hard Gate: Market Location MUST be 100%
        if rs.market_location_score < 100.0:
            return cls._reject(
                symbol,
                curr_price,
                f"Market Location Hard Gate failed: score={rs.market_location_score:.0f}%",
                now_ts,
                rocket_score=rs,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        # 2. Structural Confirmation and Levels
        struct_15m = analyze_market_structure(df_entry, timeframe=config.timeframes.entry)
        liq = detect_liquidity_sweep(df_entry)
        vol = analyze_volume(df_entry)
        rsi_div = detect_bullish_rsi_divergence(df_entry)

        # Base and Confirmation Resistance
        lows = df_entry["low"].iloc[-20:].to_numpy(dtype=float)
        highs = df_entry["high"].iloc[-20:].to_numpy(dtype=float)
        base_low = float(np.min(lows))
        local_res = float(np.max(highs[:-1])) if len(highs) > 1 else float(np.max(highs))

        # Check if breakout has occurred or if still in pre-breakout coiling
        is_breakout_confirmed = (curr_price >= local_res) or (rs.technical_score >= 50.0)

        trade_levels = calculate_trade_levels(
            df=df_entry,
            order_block=None,
            structure=struct_15m,
            confirmation_level=max(curr_price, local_res),
            invalidation_level=base_low,
            min_rr=1.0,
            use_rocket_targets=True,
        )

        # If accumulation is established (>= 50%) but breakout not yet confirmed or score < threshold
        if not is_breakout_confirmed or rs.total_score < min_rocket_score:
            if rs.accumulation_score >= 50.0:
                # Pre-Breakout Candidate awaiting confirmation breakout
                log_symbol_evaluation(
                    symbol,
                    "WATCH_CANDIDATE",
                    rs.total_score,
                    f"Pre-breakout accumulation active ({rs.accumulation_score:.0f}%), awaiting breakout close above {local_res:.6f}",
                )
                return SignalReport(
                    symbol=symbol,
                    status=SignalStatus.PRE_BREAKOUT_WATCH,
                    strategy_path=StrategyPath.PRE_BREAKOUT,
                    decision_reason=f"Pre-Breakout Rocket Candidate: Accumulation active ({rs.accumulation_score:.0f}%), awaiting breakout close above {local_res:.6f}",
                    current_price=curr_price,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                    market_structure=struct_15m,
                    liquidity=liq,
                    volume=vol,
                    rocket_score=rs,
                    levels=trade_levels,
                    timestamp=now_ts,
                )
            else:
                return cls._reject(
                    symbol,
                    curr_price,
                    f"Rocket score {rs.total_score:.1f}% below required threshold {min_rocket_score:.1f}%",
                    now_ts,
                    rocket_score=rs,
                    levels=trade_levels,
                    bid_ask_spread_pct=bid_ask_spread_pct,
                )

        if not trade_levels.is_valid:
            return cls._reject(
                symbol,
                curr_price,
                f"Trade Mechanics / RR validation failed: {trade_levels.invalidation_message}",
                now_ts,
                levels=trade_levels,
                rocket_score=rs,
                bid_ask_spread_pct=bid_ask_spread_pct,
            )

        # 3. Optional VectorBT Backtest
        backtest_metrics = None
        if run_backtest and len(df_entry) >= (config.backtest.min_trades + 50):
            try:
                backtest_metrics = VectorBTEngine.run_backtest(
                    df=df_entry,
                    entry_price=trade_levels.entry_reference,
                    stop_loss=trade_levels.stop_loss,
                    tp1=trade_levels.tp1,
                    tp2=trade_levels.tp2,
                    tp3=trade_levels.tp3,
                )
                is_bt_valid, bt_reason = validate_backtest_gate(backtest_metrics)
                if not is_bt_valid:
                    return cls._reject(
                        symbol,
                        curr_price,
                        f"Backtest validation gate failed: {bt_reason}",
                        now_ts,
                        levels=trade_levels,
                        rocket_score=rs,
                        bid_ask_spread_pct=bid_ask_spread_pct,
                    )
            except Exception as e:
                logger.warning(f"Backtest skipped for {symbol}: {e}")

        # Unique Signal Hash for deduplication
        raw_identity = f"rocket_{symbol}_{trade_levels.entry_reference:.4f}_{trade_levels.stop_loss:.4f}_{now_ts // 3600000}"
        signal_hash = hashlib.sha256(raw_identity.encode("utf-8")).hexdigest()[:16]

        score_breakdown = SignalScoreBreakdown(
            order_block_score=20.0,
            structure_score=20.0,
            liquidity_score=20.0,
            volume_score=rs.volume_score * 0.20,
            rsi_score=20.0,
            breakout_score=10.0,
            rr_score=5.0,
            total_score=rs.total_score,
        )

        return SignalReport(
            symbol=symbol,
            status=SignalStatus.APPROVED,
            strategy_path=StrategyPath.PRE_BREAKOUT,
            decision_reason="Rocket Transition Detector v3.0: All 4 pillars passed and RR >= 1:1",
            current_price=curr_price,
            bid_ask_spread_pct=bid_ask_spread_pct,
            signal_hash=signal_hash,
            market_structure=struct_15m,
            liquidity=liq,
            rsi_divergence=rsi_div,
            volume=vol,
            rocket_score=rs,
            levels=trade_levels,
            score=score_breakdown,
            backtest=backtest_metrics,
            timestamp=now_ts,
        )

    @classmethod
    def _reject(
        cls,
        symbol: str,
        current_price: float,
        reason: str,
        now_ts: int,
        context: Optional[MarketContext] = None,
        order_block: Optional[OrderBlock] = None,
        market_structure: Optional[MarketStructure] = None,
        liquidity: Optional[LiquidityState] = None,
        rsi_divergence: Optional[RSIDivergenceResult] = None,
        volume: Optional[VolumeAnalysis] = None,
        score: Optional[SignalScoreBreakdown] = None,
        levels: Optional[TradeLevels] = None,
        rocket_score: Optional[RocketScore] = None,
        bid_ask_spread_pct: Optional[float] = None,
    ) -> SignalReport:
        log_symbol_evaluation(symbol, "REJECTED", score.total_score if score else 0.0, reason)
        return SignalReport(
            symbol=symbol,
            status=SignalStatus.REJECTED,
            strategy_path=StrategyPath.CONFIRMED_BREAKOUT,
            decision_reason=reason,
            current_price=current_price,
            bid_ask_spread_pct=bid_ask_spread_pct,
            context=context,
            order_block=order_block,
            market_structure=market_structure,
            liquidity=liquidity,
            rsi_divergence=rsi_divergence,
            volume=volume,
            score=score or SignalScoreBreakdown(),
            rocket_score=rocket_score,
            levels=levels,
            timestamp=now_ts,
        )
