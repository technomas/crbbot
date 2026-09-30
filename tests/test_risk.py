"""Unit tests for Risk Management, Position Sizing, and RR verification."""

import pandas as pd
import pytest
from src.risk.position_size import calculate_spot_position_size
from src.risk.levels import calculate_trade_levels


def test_spot_position_sizing_normal():
    # Capital: 1000 USDT, Risk: 1% = 10 USDT
    # Entry: 100, SL: 95 (Stop distance = 5%)
    # Position size = 10 / 0.05 = 200 USDT
    pos, risk, valid, msg = calculate_spot_position_size(
        entry_price=100.0,
        stop_loss_price=95.0,
        capital=1000.0,
        risk_percent=1.0,
        max_position_percent=25.0,
    )
    assert valid is True
    assert pos == 200.0
    assert risk == 10.0


def test_position_sizing_capped():
    # Stop distance = 1% (Entry 100, SL 99)
    # Raw position = 10 / 0.01 = 1000 USDT
    # But max cap = 25% of 1000 = 250 USDT
    pos, risk, valid, _ = calculate_spot_position_size(
        entry_price=100.0,
        stop_loss_price=99.0,
        capital=1000.0,
        risk_percent=1.0,
        max_position_percent=25.0,
    )
    assert valid is True
    assert pos == 250.0  # Capped at 250!
    assert risk == 2.50


def test_micro_stop_loss_rejected():
    # Stop loss only 0.2% away (inside market noise)
    pos, _, valid, msg = calculate_spot_position_size(
        entry_price=100.0,
        stop_loss_price=99.8,
        capital=1000.0,
    )
    assert valid is False
    assert "too tight" in msg


def test_stop_loss_above_entry_rejected():
    pos, _, valid, msg = calculate_spot_position_size(
        entry_price=100.0,
        stop_loss_price=102.0,
        capital=1000.0,
    )
    assert valid is False
    assert "strictly below" in msg


def test_trade_levels_rr_targets():
    df = pd.DataFrame({
        "open": [100.0] * 30,
        "high": [101.0] * 30,
        "low": [99.0] * 30,
        "close": [100.0] * 30,
        "volume": [1000.0] * 30,
    })

    levels = calculate_trade_levels(
        df=df,
        order_block=None,
        structure=None,
        confirmation_level=100.0,
        invalidation_level=96.0,
        min_rr=1.5,
        capital=1000.0,
    )
    assert levels.is_valid is True
    assert levels.rr_tp1 >= 1.5
    assert levels.tp1 > levels.entry_reference
    assert levels.tp2 > levels.tp1
    assert levels.tp3 > levels.tp2
    assert levels.stop_loss < levels.invalidation_level
