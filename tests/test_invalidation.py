"""Unit tests for Bearish Invalidation level and proximity calculation."""

import pandas as pd
import pytest
from src.strategy.invalidation import (
    calculate_bearish_invalidation_level,
    evaluate_invalidation_proximity,
)
from src.models import OrderBlock, OBStatus, OBType


def test_invalidation_breached():
    current_price = 94.0
    inval_level = 95.0
    conf_level = 100.0

    is_inv, dist, desc = evaluate_invalidation_proximity(
        current_price=current_price,
        invalidation_level=inval_level,
        confirmation_level=conf_level,
    )
    assert is_inv is True
    assert "ملغاة" in desc


def test_invalidation_proximity_warning():
    """Price is slightly above invalidation level (distance <= 0.8%)."""
    inval_level = 100.0
    current_price = 100.5  # 0.5% distance
    conf_level = 110.0

    is_inv, dist, desc = evaluate_invalidation_proximity(
        current_price=current_price,
        invalidation_level=inval_level,
        confirmation_level=conf_level,
    )
    assert is_inv is False
    assert dist <= 0.8
    assert "قريب جداً" in desc
