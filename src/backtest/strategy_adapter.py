"""Strategy Adapter for historical simulation.
Bridges OHLCV data directly into Strategy Engine to ensure Live Strategy == Backtest Strategy.
Supports both Path A (Confirmed Breakout) and Path B (Pre-Breakout -> Breakout).
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional
import pandas as pd
from src.strategy.order_block import detect_bullish_order_blocks
from src.strategy.market_structure import analyze_market_structure
from src.strategy.liquidity import detect_liquidity_sweep
from src.strategy.confirmation import calculate_bullish_confirmation_level, check_bullish_confirmation
from src.strategy.invalidation import calculate_bearish_invalidation_level
from src.strategy.pre_breakout import evaluate_pre_breakout
from src.indicators.divergence import detect_bullish_rsi_divergence
from src.indicators.volume import analyze_volume
from src.risk.levels import calculate_trade_levels
from src.config import config


class StrategyAdapter:
    """Evaluates strategy signals at specific historical bars without future leakage."""

    @staticmethod
    def evaluate_bar(
        df: pd.DataFrame,
        symbol: str,
        t: int,
    ) -> Optional[Dict[str, Any]]:
        """Evaluates causal strategy entry conditions at candle index t.

        Returns:
            Dict containing trade entry, SL, and TP levels if setup triggered, else None.
        """
        if t < 50:
            return None

        # 1. Market structure on 15M up to bar t
        struct = analyze_market_structure(df, eval_index=t)

        # 2. Bullish Order block up to bar t
        obs = detect_bullish_order_blocks(
            df=df,
            symbol=symbol,
            timeframe=config.timeframes.entry,
            eval_index=t,
        )
        active_ob = obs[-1] if obs else None

        # Path B check: Pre-breakout accumulation
        pre_breakout = None
        if config.strategy.pre_breakout.enabled:
            pre_breakout = evaluate_pre_breakout(df, symbol=symbol, eval_index=t)

        # Must have either a valid OB or an approved pre-breakout accumulation setup
        if not active_ob and not (pre_breakout and pre_breakout.is_watch_candidate):
            return None

        # 3. Liquidity sweep
        liq = detect_liquidity_sweep(df, eval_index=t)
        if config.strategy.require_liquidity_sweep and not liq.confirmed:
            return None

        # 4. RSI divergence
        rsi_div = detect_bullish_rsi_divergence(df, eval_index=t)
        if config.strategy.require_rsi_divergence and not rsi_div.valid:
            return None

        # 5. Volume check
        vol = analyze_volume(df, eval_index=t)
        if config.strategy.require_volume_confirmation and not vol.is_volume_confirmed:
            return None

        # 6. Confirmation level and Invalidation level
        conf_level = calculate_bullish_confirmation_level(df, active_ob, struct, eval_index=t)
        inval_level = calculate_bearish_invalidation_level(df, active_ob, struct, eval_index=t)

        is_confirmed, _, _ = check_bullish_confirmation(
            df,
            conf_level,
            min_volume_ratio=config.strategy.volume.breakout_volume_ratio,
            eval_index=t,
        )
        if not is_confirmed:
            return None

        # 7. Unified Trade Levels
        levels = calculate_trade_levels(
            df=df,
            order_block=active_ob,
            structure=struct,
            confirmation_level=conf_level,
            invalidation_level=inval_level,
            eval_index=t,
        )

        if not levels.is_valid:
            return None

        return {
            "entry_price": levels.entry_reference,
            "stop_loss": levels.stop_loss,
            "tp1": levels.tp1,
            "tp2": levels.tp2,
            "tp3": levels.tp3,
            "rr_tp1": levels.rr_tp1,
            "risk_dist": levels.entry_reference - levels.stop_loss,
        }
