"""Calculation of Entry Zone, Stop Loss, Multiple Take Profits, and RR.
Single source of truth for Live execution, Backtesting, and Telegram reporting.
"""

from __future__ import annotations
from typing import Optional
import pandas as pd
from src.models import TradeLevels, OrderBlock, MarketStructure
from src.indicators.atr import calculate_atr
from src.risk.position_size import calculate_spot_position_size
from src.config import config


def calculate_trade_levels(
    df: pd.DataFrame,
    order_block: Optional[OrderBlock],
    structure: Optional[MarketStructure],
    confirmation_level: float,
    invalidation_level: float,
    min_rr: Optional[float] = None,
    capital: Optional[float] = None,
    risk_percent: Optional[float] = None,
    max_position_percent: Optional[float] = None,
    eval_index: Optional[int] = None,
    use_rocket_targets: bool = False,
) -> TradeLevels:
    """Calculates entry zones, stop loss, and TP targets.
    Unified single source of truth across Live, Backtesting, and Notifications.
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    current_price = float(df["close"].iloc[idx])

    min_required_rr = min_rr if min_rr is not None else config.risk.min_rr
    cap = capital if capital is not None else config.risk.capital
    r_pct = risk_percent if risk_percent is not None else config.risk.risk_percent
    max_pos_pct = max_position_percent if max_position_percent is not None else config.risk.max_position_percent

    atr_series = calculate_atr(df, period=14)
    atr_val = float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else (current_price * 0.01)

    entry_ref = max(current_price, confirmation_level)
    entry_zone_low = round(confirmation_level * 0.999, 8)
    entry_zone_high = round(entry_ref * 1.002, 8)

    # Stop Loss calculation:
    # Placed below invalidation level minus ATR buffer
    raw_sl = invalidation_level - (0.1 * atr_val)

    # Ensure SL distance from entry satisfies min_stop_distance_atr_mult
    min_dist = config.risk.min_stop_distance_atr_mult * atr_val
    if (entry_ref - raw_sl) < min_dist:
        raw_sl = entry_ref - min_dist

    stop_loss = round(raw_sl, 8)
    risk_dist = entry_ref - stop_loss

    if risk_dist <= 0:
        return TradeLevels(
            entry_reference=entry_ref,
            entry_zone_low=entry_zone_low,
            entry_zone_high=entry_zone_high,
            confirmation_level=confirmation_level,
            invalidation_level=invalidation_level,
            stop_loss=stop_loss,
            tp1=entry_ref,
            tp2=entry_ref,
            tp3=entry_ref,
            stop_distance_pct=0.0,
            rr_tp1=0.0,
            rr_tp2=0.0,
            rr_tp3=0.0,
            position_size_usdt=0.0,
            risk_amount_usdt=0.0,
            is_valid=False,
            invalidation_message="Stop loss is at or above entry price",
        )

    stop_dist_pct = round((risk_dist / entry_ref) * 100, 2)

    if use_rocket_targets:
        # Rocket Transition Detector v3.0 Targets:
        # TP1: +3.0% (Partial take profit + move SL to BE)
        # TP2: +6.0%
        # TP3: +9.0% (Trailing Stop Trigger)
        tp1 = round(entry_ref * 1.030, 8)
        tp2 = round(entry_ref * 1.060, 8)
        tp3 = round(entry_ref * 1.090, 8)

        rr_tp1 = round(3.0 / max(stop_dist_pct, 1e-4), 2)
        rr_tp2 = round(6.0 / max(stop_dist_pct, 1e-4), 2)
        rr_tp3 = round(9.0 / max(stop_dist_pct, 1e-4), 2)
        rr_blended = round(4.5 / max(stop_dist_pct, 1e-4), 2)

        # Hard Gate: RR (evaluated against TP2 / blended) must be >= 1:1
        if rr_tp2 < 1.0:
            return TradeLevels(
                entry_reference=entry_ref,
                entry_zone_low=entry_zone_low,
                entry_zone_high=entry_zone_high,
                confirmation_level=confirmation_level,
                invalidation_level=invalidation_level,
                stop_loss=stop_loss,
                tp1=tp1,
                tp2=tp2,
                tp3=tp3,
                stop_distance_pct=stop_dist_pct,
                rr_tp1=rr_tp1,
                rr_tp2=rr_tp2,
                rr_tp3=rr_tp3,
                rr_blended=rr_blended,
                position_size_usdt=0.0,
                risk_amount_usdt=0.0,
                is_valid=False,
                invalidation_message=f"Risk to Reward ({rr_tp2}) is below minimum requirement 1:1",
            )
    else:
        # Multiple Take Profit Targets based on R multiples
        tp1 = round(entry_ref + (1.5 * risk_dist), 8)
        tp2 = round(entry_ref + (2.5 * risk_dist), 8)
        tp3 = round(entry_ref + (4.0 * risk_dist), 8)

        rr_tp1 = 1.5
        rr_tp2 = 2.5
        rr_tp3 = 4.0
        rr_blended = 2.0

        # Risk to Reward Validation
        if rr_tp1 < min_required_rr:
            return TradeLevels(
                entry_reference=entry_ref,
                entry_zone_low=entry_zone_low,
                entry_zone_high=entry_zone_high,
                confirmation_level=confirmation_level,
                invalidation_level=invalidation_level,
                stop_loss=stop_loss,
                tp1=tp1,
                tp2=tp2,
                tp3=tp3,
                stop_distance_pct=stop_dist_pct,
                rr_tp1=rr_tp1,
                rr_tp2=rr_tp2,
                rr_tp3=rr_tp3,
                rr_blended=rr_blended,
                position_size_usdt=0.0,
                risk_amount_usdt=0.0,
                is_valid=False,
                invalidation_message=f"Risk to Reward ({rr_tp1}) is below minimum requirement ({min_required_rr})",
            )

    # Position sizing
    pos_size, eff_risk, is_pos_valid, pos_msg = calculate_spot_position_size(
        entry_price=entry_ref,
        stop_loss_price=stop_loss,
        capital=cap,
        risk_percent=r_pct,
        max_position_percent=max_pos_pct,
    )

    if not is_pos_valid:
        return TradeLevels(
            entry_reference=entry_ref,
            entry_zone_low=entry_zone_low,
            entry_zone_high=entry_zone_high,
            confirmation_level=confirmation_level,
            invalidation_level=invalidation_level,
            stop_loss=stop_loss,
            tp1=tp1,
            tp2=tp2,
            tp3=tp3,
            stop_distance_pct=stop_dist_pct,
            rr_tp1=rr_tp1,
            rr_tp2=rr_tp2,
            rr_tp3=rr_tp3,
            position_size_usdt=0.0,
            risk_amount_usdt=0.0,
            is_valid=False,
            invalidation_message=pos_msg,
        )

    return TradeLevels(
        entry_reference=round(entry_ref, 8),
        entry_zone_low=entry_zone_low,
        entry_zone_high=entry_zone_high,
        confirmation_level=confirmation_level,
        invalidation_level=invalidation_level,
        stop_loss=stop_loss,
        tp1=tp1,
        tp2=tp2,
        tp3=tp3,
        stop_distance_pct=stop_dist_pct,
        rr_tp1=rr_tp1,
        rr_tp2=rr_tp2,
        rr_tp3=rr_tp3,
        position_size_usdt=pos_size,
        risk_amount_usdt=eff_risk,
        is_valid=True,
    )
