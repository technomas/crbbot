"""Comprehensive Unit & Synthetic Tests for MEXC Rocket Transition Detector v3.0."""

import time
from typing import Tuple
import numpy as np
import pandas as pd
import pytest
from src.strategy.rocket_scoring import (
    evaluate_market_location,
    evaluate_accumulation_strength,
    evaluate_volume_momentum,
    evaluate_technical_setup,
    estimate_explosion_timing,
    calculate_rocket_score,
)
from src.strategy.signal_engine import SignalEngine
from src.models import SignalStatus, RocketScore
from src.risk.levels import calculate_trade_levels
from src.telegram.notifier import TelegramNotifier


def generate_downtrend_to_accumulation(n_bars: int = 100) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Generates synthetic data transitioning from steep downtrend to base accumulation."""
    end_ts = 1700000000000
    tf_entry_ms = 15 * 60 * 1000
    tf_macro_ms = 4 * 60 * 60 * 1000

    # Macro 4H dataframe (40 bars): steep 40% drop from 100 to 60, then flat around 60
    macro_prices = []
    for i in range(40):
        if i < 25:
            macro_prices.append(100.0 - (i * 1.6))  # drops from 100 to ~60
        else:
            macro_prices.append(60.0 + np.sin(i) * 0.5)

    df_macro = pd.DataFrame({
        "timestamp": [end_ts - (40 - 1 - i) * tf_macro_ms for i in range(40)],
        "open": macro_prices,
        "high": [p + 1.0 for p in macro_prices],
        "low": [p - 1.0 for p in macro_prices],
        "close": macro_prices,
        "volume": [5000.0] * 40,
    })

    # Entry 15M dataframe (n_bars): Base accumulation around 60
    entry_prices = []
    highs = []
    lows = []
    opens = []
    closes = []
    volumes = []

    for i in range(n_bars):
        if i < 70:
            p = 60.0 + np.sin(i / 3.0) * 0.4
            opens.append(p)
            highs.append(p + 0.3)
            lows.append(p - 0.3)
            closes.append(p + 0.05)
            volumes.append(1000.0)
        elif i == 70:
            # Liquidity sweep below 59.0
            opens.append(59.8)
            lows.append(58.5)  # Sweep below base
            highs.append(59.9)
            closes.append(59.6)  # Reclaim closing
            volumes.append(2500.0)
        elif i < 98:
            # Volatility compression & Whale absorption: high volume, extremely tight range, lower wicks
            p = 60.0
            opens.append(p - 0.05)
            highs.append(p + 0.08)
            lows.append(p - 0.08)
            closes.append(p + 0.04)
            volumes.append(3200.0)
        elif i == 98:
            # Minor pullback candle before explosion
            opens.append(60.1)
            highs.append(60.15)
            lows.append(59.8)
            closes.append(59.85)
            volumes.append(2800.0)
        else:
            # Micro-downtrend break / textbook Bullish Engulfing momentum candle
            opens.append(59.85)
            highs.append(60.9)
            lows.append(59.8)
            closes.append(60.8)
            volumes.append(4500.0)

    df_entry = pd.DataFrame({
        "timestamp": [end_ts - (n_bars - 1 - i) * tf_entry_ms for i in range(n_bars)],
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": volumes,
    })

    return df_entry, df_macro


def test_market_location_hard_gate():
    """Market Location must be 100% or reject immediately."""
    df_entry, df_macro = generate_downtrend_to_accumulation(100)

    # Valid scenario: ~40% drawdown, price at support, RSI oversold
    loc_res = evaluate_market_location(df_macro=df_macro, df_entry=df_entry)
    assert loc_res.is_valid is True
    assert loc_res.score == 100.0
    assert loc_res.drawdown_pct >= 30.0

    # Invalid scenario: Only 5% drop (fails drawdown requirement)
    df_flat = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(50)],
        "open": [100.0] * 50,
        "high": [101.0] * 50,
        "low": [99.0] * 50,
        "close": [100.0] * 50,
        "volume": [1000.0] * 50,
    })
    loc_invalid = evaluate_market_location(df_macro=None, df_entry=df_flat)
    assert loc_invalid.is_valid is False
    assert loc_invalid.score == 0.0
    assert "Drawdown" in loc_invalid.reason


def test_rocket_scoring_pillars():
    """Tests 4-pillar calculations and composite qualification."""
    df_entry, df_macro = generate_downtrend_to_accumulation(100)

    rs = calculate_rocket_score(df_entry=df_entry, df_conf=None, df_macro=df_macro)
    assert rs.market_location_score == 100.0
    assert rs.accumulation_score >= 50.0
    assert rs.volume_score >= 50.0
    assert rs.technical_score >= 50.0
    assert rs.total_score >= 70.0
    assert rs.is_qualified is True
    assert len(rs.detected_patterns) >= 2


def test_explosion_timing_estimation():
    """Tests timing classifications based on compression and volume acceleration."""
    timing_fast = estimate_explosion_timing(None, None, pd.DataFrame(), comp_ratio=0.55, vol_accel=1.35)
    assert timing_fast == "قريب جداً (1-4 ساعات)"

    timing_med = estimate_explosion_timing(None, None, pd.DataFrame(), comp_ratio=0.72, vol_accel=1.10)
    assert timing_med == "قريب (4-12 ساعة)"

    timing_slow = estimate_explosion_timing(None, None, pd.DataFrame(), comp_ratio=0.85, vol_accel=1.0)
    assert timing_slow == "متوسط (12-24 ساعة)"


def test_trade_mechanics_and_rr_gate():
    """Tests fixed targets (TP1: +3%, TP2: +6%, TP3: +9%) and RR >= 1:1 gate."""
    df = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(50)],
        "open": [100.0] * 50,
        "high": [100.5] * 50,
        "low": [99.5] * 50,
        "close": [100.0] * 50,
        "volume": [1000.0] * 50,
    })

    # Normal stop loss: invalidation at 97.0 (stop distance ~ 3.1%)
    # TP1 = 103.0 (+3%), TP2 = 106.0 (+6%), TP3 = 109.0 (+9%)
    # RR to TP2 = 6.0 / 3.1 = 1.93 >= 1:1 -> VALID
    levels_valid = calculate_trade_levels(
        df=df,
        order_block=None,
        structure=None,
        confirmation_level=100.0,
        invalidation_level=97.0,
        use_rocket_targets=True,
    )
    assert levels_valid.is_valid is True
    assert levels_valid.tp1 == 103.0
    assert levels_valid.tp2 == 106.0
    assert levels_valid.tp3 == 109.0
    assert levels_valid.rr_tp2 >= 1.0

    # Stop loss too far: invalidation at 92.0 (stop distance ~ 8.1%)
    # RR to TP2 = 6.0 / 8.1 = 0.74 < 1:1 -> REJECTED
    levels_invalid = calculate_trade_levels(
        df=df,
        order_block=None,
        structure=None,
        confirmation_level=100.0,
        invalidation_level=92.0,
        use_rocket_targets=True,
    )
    assert levels_invalid.is_valid is False
    assert "below minimum requirement 1:1" in levels_invalid.invalidation_message


def test_telegram_strict_arabic_template():
    """Verifies that format_rocket_message exactly matches Section 7 Master Template."""
    df_entry, df_macro = generate_downtrend_to_accumulation(100)
    report = SignalEngine.evaluate_rocket_symbol(
        symbol="TON/USDT",
        df_entry=df_entry,
        df_macro=df_macro,
        run_backtest=False,
    )

    notifier = TelegramNotifier(bot_token="fake_token", chat_id="fake_chat")
    msg = notifier.format_rocket_message(report)

    # Validate exact required sections and text strings
    assert "🚀🚀🚀 إشارة تداول - صاروخ مكتشف 🚀🚀🚀" in msg
    assert "💎 العملة: TON/USDT" in msg
    assert "💰 السعر الحالي:" in msg
    assert "⏰ توقيت الانفجار:" in msg
    assert "⭐ تقييم الصاروخ:" in msg
    assert "💪 درجة الثقة:" in msg
    assert "🎯 تفاصيل الصفقة:" in msg
    assert "📍 نقطة الدخول:" in msg
    assert "🛑 وقف الخسارة:" in msg
    assert "✅ الهدف الأول:" in msg
    assert "(+3.0%)" in msg
    assert "✅ الهدف الثاني:" in msg
    assert "(+6.0%)" in msg
    assert "✅ الهدف الثالث:" in msg
    assert "(نقطة تعادل/تتبع)" in msg
    assert "⚖️ مخاطرة/عائد: 1:" in msg
    assert "🔍 أنماط التجميع المكتشفة:" in msg
    assert "📊 تفاصيل التحليل:" in msg
    assert "• قوة التجميع:" in msg
    assert "• زخم الحجم:" in msg
    assert "• الإعداد الفني:" in msg
    assert "• موقع السوق:" in msg
    assert "💡 استراتيجية التداول:" in msg
    assert "⚠️ إدارة المخاطرة:" in msg
    assert "🕒 وقت التحليل:" in msg
    assert "(توقيت مكة)" in msg
    assert "🔔 نظام اكتشاف الصواريخ المتقدم" in msg


def test_synthetic_rejection_of_unending_downtrend():
    """Synthetic test: An unceasing monotonic downtrend with no base must be REJECTED."""
    # Prices plummeting continuously from 100 to 20 with high selling volume and no base
    df_drop = pd.DataFrame({
        "timestamp": [1700000000000 + i * 900000 for i in range(80)],
        "open": [100.0 - i * 1.0 for i in range(80)],
        "high": [100.5 - i * 1.0 for i in range(80)],
        "low": [98.5 - i * 1.0 for i in range(80)],
        "close": [99.0 - i * 1.0 for i in range(80)],
        "volume": [2000.0 + i * 50.0 for i in range(80)],
    })

    rep = SignalEngine.evaluate_rocket_symbol(
        symbol="FALL/USDT",
        df_entry=df_drop,
        run_backtest=False,
    )
    # Must be rejected because price is not at a stable support and no compression/reclaim exists
    assert rep.status == SignalStatus.REJECTED
