"""SPOT Position Sizing and Capital Allocation.
Reads all risk constraints strictly from config.risk without hard-coded numbers.
"""

from __future__ import annotations
from typing import Tuple, Optional
from src.config import config


def calculate_spot_position_size(
    entry_price: float,
    stop_loss_price: float,
    capital: Optional[float] = None,
    risk_percent: Optional[float] = None,
    max_position_percent: Optional[float] = None,
    min_notional_usdt: Optional[float] = None,
) -> Tuple[float, float, bool, str]:
    """Calculates SPOT position size in USDT based on predefined risk amount.

    Risk Amount = Capital * (risk_percent / 100)
    Stop Distance % = (Entry - SL) / Entry
    Position Size = Risk Amount / Stop Distance %
    Capped at (max_position_percent / 100) * Capital.

    Returns:
        (position_size_usdt, risk_amount_usdt, is_valid, message)
    """
    cap = capital if capital is not None else config.risk.capital
    r_pct = risk_percent if risk_percent is not None else config.risk.risk_percent
    max_pos_pct = max_position_percent if max_position_percent is not None else config.risk.max_position_percent
    min_pos = min_notional_usdt if min_notional_usdt is not None else config.risk.min_position_usdt

    if entry_price <= 0 or stop_loss_price <= 0:
        return 0.0, 0.0, False, "Invalid non-positive price"

    if stop_loss_price >= entry_price:
        return 0.0, 0.0, False, f"Stop loss ({stop_loss_price}) must be strictly below entry ({entry_price})"

    stop_distance = entry_price - stop_loss_price
    stop_pct = stop_distance / entry_price

    # Prevent micro-stops and excessively wide stops using config values
    min_stop_pct = config.risk.min_stop_distance_pct
    max_stop_pct = config.risk.max_stop_distance_pct

    if stop_pct < min_stop_pct:
        return 0.0, 0.0, False, f"Stop distance {stop_pct * 100:.2f}% is too tight (< {min_stop_pct * 100:.1f}%)"

    if stop_pct > max_stop_pct:
        return 0.0, 0.0, False, f"Stop distance {stop_pct * 100:.2f}% is excessively wide (> {max_stop_pct * 100:.1f}%)"

    risk_amount = cap * (r_pct / 100.0)
    raw_position_size = risk_amount / stop_pct

    # Max position cap
    max_allowed_position = cap * (max_pos_pct / 100.0)
    final_position = min(raw_position_size, max_allowed_position)

    if final_position < min_pos:
        return 0.0, 0.0, False, f"Calculated position {final_position:.2f} USDT is below minimum {min_pos} USDT"

    effective_risk = final_position * stop_pct

    return round(final_position, 2), round(effective_risk, 2), True, "Position sized successfully"
