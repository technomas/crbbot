"""Tests for scoring decisions."""

from src.classifier import SymbolState
from src.regime import MarketRegime
from src.scoring import evaluate_signal


def get_settings():
    return {
        "strategy": {
            "min_rvol_breakout": 1.5,
            "max_runup_from_support_pct": 25.0,
            "max_distance_from_breakout_atr": 1.5,
            "min_headroom_pct": 12.0,
            "max_spread_pct_signal": 0.5,
            "min_depth_usd": 5000.0,
            "max_est_slippage_pct": 0.35,
            "allow_early_setup": False,
            "strong_bear_requires_relative_strength": 5.0,
        },
        "scoring": {
            "confirmed_threshold": 70.0,
            "early_threshold": 55.0,
            "weights": {
                "structure": 0.18,
                "accumulation": 0.15,
                "volume": 0.15,
                "breakout": 0.15,
                "relative_strength": 0.12,
                "liquidity": 0.15,
                "headroom": 0.10,
            },
            "penalties": {
                "late_entry": 15.0,
                "strong_bear_market": 10.0,
                "low_depth": 10.0,
                "near_resistance": 10.0,
            },
        },
        "risk": {
            "invalidation_atr_multiplier": 0.5
        },
    }


def make_features():
    return {
        "valid": True,
        "close": 1.10,
        "resistance": 1.00,
        "support": 0.90,
        "next_resistance": 1.30,
        "atr": 0.02,
        "atr_pct": 1.8,
        "rvol": 2.5,
        "rsi14": 58.0,
        "higher_low": True,
        "higher_high": True,
        "range_contraction": True,
        "atr_contraction": True,
        "volume_dry_up": True,
        "close_above_ema20": True,
        "close_above_ema50": True,
        "uptrend_1h": True,
        "downtrend_1h": False,
        "close_above_ema20_4h": True,
        "close_above_ema50_4h": True,
        "uptrend_4h": True,
        "downtrend_4h": False,
        "distance_from_breakout_pct": 10.0,
        "distance_from_breakout_atr": 0.8,
        "runup_from_support_pct": 12.0,
        "headroom_pct": 18.0,
        "candle_range_pct": 2.0,
        "relative_strength_72h": 4.0,
    }


def test_confirmed_breakout_with_good_liquidity():
    settings = get_settings()
    feat = make_features()

    liquidity = {
        "spread_pct": 0.2,
        "bid_depth_1pct_usd": 20000.0,
        "ask_depth_1pct_usd": 18000.0,
        "est_slippage_pct": 0.1,
        "bid_ask_imbalance": 0.1,
    }

    decision = evaluate_signal(
        symbol="XYZ/USDT",
        state_name=SymbolState.BREAKOUT,
        feat=feat,
        liquidity=liquidity,
        regime=MarketRegime.NEUTRAL,
        settings=settings,
    )

    assert decision.action == "CONFIRMED_BREAKOUT"
    # 18% headroom must not be reported as a perfect 100/100 headroom score;
    # full score is reached only at the 30% configured/default threshold.
    assert decision.score is not None and decision.score.headroom == 60.0


def test_late_extension_rejected():
    settings = get_settings()
    feat = make_features()
    feat["runup_from_support_pct"] = 40.0

    liquidity = {
        "spread_pct": 0.2,
        "bid_depth_1pct_usd": 20000.0,
        "ask_depth_1pct_usd": 18000.0,
        "est_slippage_pct": 0.1,
        "bid_ask_imbalance": 0.1,
    }

    decision = evaluate_signal(
        symbol="XYZ/USDT",
        state_name=SymbolState.LATE_EXTENSION,
        feat=feat,
        liquidity=liquidity,
        regime=MarketRegime.NEUTRAL,
        settings=settings,
    )

    assert decision.action == "NO_TRADE"