"""Adapter that runs the original `src` strategy on the same candles.

This exists only for an apples-to-apples baseline comparison. The old modules
are left untouched under `src/`; they are not used by the new scanner.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


LEGACY_SETTINGS: dict[str, Any] = {
    "exchange": {
        "quote_asset": "USDT", "signal_timeframe": "1h", "structure_timeframe": "4h",
        "trend_timeframe": "1d", "candle_limit": {"1h": 220, "4h": 180, "1d": 120},
        "request_timeout_ms": 12000, "max_retries": 2, "retry_backoff_seconds": 0.7,
        "orderbook_depth_limit": 50, "orderbook_notional_usd": 1000.0,
    },
    "universe": {
        "quote_asset": "USDT", "min_volume_usd": 500000.0, "max_volume_usd": None,
        "max_spread_pct": 0.6, "top_n_by_volume": 120, "max_signals_per_run": 5, "min_price_usd": 0.000001,
    },
    "strategy": {
        "min_bars": 80, "resistance_lookback": 120, "support_lookback": 120, "fractal_k": 3,
        "min_rvol_breakout": 1.4, "max_runup_from_support_pct": 35.0,
        "max_distance_from_breakout_atr": 2.5, "min_headroom_pct": 8.0,
        "max_spread_pct_signal": 0.6, "min_depth_usd": 3000.0, "max_est_slippage_pct": 0.5,
        "min_relative_strength_72h": -5.0, "allow_early_setup": True,
        "strong_bear_requires_relative_strength": 3.0, "unknown_liquidity_score": 45.0,
        "min_liquidity_score_confirmed": 35.0, "min_liquidity_score_early": 25.0,
    },
    "scoring": {
        "confirmed_threshold": 65.0, "early_threshold": 48.0,
        "weights": {"structure": 0.18, "accumulation": 0.15, "volume": 0.15, "breakout": 0.15,
                    "relative_strength": 0.12, "liquidity": 0.15, "headroom": 0.10},
        "penalties": {"late_entry": 8.0, "strong_bear_market": 8.0, "low_depth": 5.0, "near_resistance": 5.0},
    },
    "risk": {"fee_pct": 0.1, "slippage_pct": 0.15, "invalidation_atr_multiplier": 0.5},
    "dedup": {"state_file": "data/sent_signals.json", "window_hours": 4},
    "runtime": {"dry_run": True, "log_rejections": True},
}


def _to_old(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["timestamp"] = pd.to_datetime(d["ts"], unit="ms", utc=True)
    return d[["timestamp", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


class LegacyEvaluator:
    """Point-in-time evaluation of the old strategy. No future rows are passed."""

    def __init__(self, frames: dict[str, pd.DataFrame], benchmarks: dict[str, dict[str, pd.DataFrame]], symbol: str):
        from src.features import add_indicators

        self.symbol = symbol
        self.frames = frames
        self.df1_old = _to_old(frames["1h"])
        self.df4_old = _to_old(frames["4h"])
        self.ind1 = add_indicators(self.df1_old)
        self.ind4 = add_indicators(self.df4_old)
        self.ct1 = frames["1h"]["close_time"].to_numpy(np.int64)
        self.ct4 = frames["4h"]["close_time"].to_numpy(np.int64)
        btc1 = benchmarks.get("btc", {}).get("1h")
        btc4 = benchmarks.get("btc", {}).get("4h")
        self.btc1 = _to_old(btc1)[["timestamp", "close"]] if btc1 is not None and not btc1.empty else None
        self.btc4 = _to_old(btc4)[["timestamp", "close"]] if btc4 is not None and not btc4.empty else None
        self.ct_btc1 = btc1["close_time"].to_numpy(np.int64) if btc1 is not None and not btc1.empty else None
        self.ct_btc4 = btc4["close_time"].to_numpy(np.int64) if btc4 is not None and not btc4.empty else None

    def evaluate(self, asof_ms: int) -> Any | None:
        from src.classifier import SymbolState, classify_symbol
        from src.features import build_feature_snapshot
        from src.regime import MarketRegime, classify_btc_regime
        from src.scoring import evaluate_signal

        i1 = int(np.searchsorted(self.ct1, int(asof_ms), side="right")) - 1
        i4 = int(np.searchsorted(self.ct4, int(asof_ms), side="right")) - 1
        if i1 < 80 or i4 < 50:
            return None
        d1 = self.ind1.iloc[:i1 + 1].reset_index(drop=True)
        d4 = self.ind4.iloc[:i4 + 1].reset_index(drop=True)
        btc1 = None
        if self.btc1 is not None:
            ib1 = int(np.searchsorted(self.ct_btc1, int(asof_ms), side="right")) - 1
            btc1 = self.btc1.iloc[:ib1 + 1].reset_index(drop=True) if ib1 >= 0 else None
        feat = build_feature_snapshot(d1, d4, btc1, LEGACY_SETTINGS)
        if not feat.get("valid", False):
            return None
        # The old runner injected the live ticker spread here. Backtests have no
        # historical ticker spread, so use the same candle-range proxy as the new
        # system instead of leaving it as the 999 sentinel (which would block all trades).
        tail = self.frames["1h"].iloc[max(0, i1 - 23):i1 + 1]
        range_pct = ((tail["high"] - tail["low"]) / tail["close"] * 100.0).to_numpy(float)
        feat["ticker_spread_pct"] = max(0.02, float(np.median(range_pct)) / 6.0)
        regime = MarketRegime.UNKNOWN
        if self.btc4 is not None:
            ib4 = int(np.searchsorted(self.ct_btc4, int(asof_ms), side="right")) - 1
            if ib4 >= 49:
                regime = classify_btc_regime(self.btc4.iloc[:ib4 + 1].reset_index(drop=True))
        state, _ = classify_symbol(feat, regime, LEGACY_SETTINGS)
        if state in (SymbolState.DOWNTREND, SymbolState.SIDEWAYS, SymbolState.INSUFFICIENT_DATA,
                     SymbolState.LATE_EXTENSION, SymbolState.PUMP_RISK):
            return None
        decision = evaluate_signal(self.symbol, state, feat, None, regime, LEGACY_SETTINGS)
        if decision.action not in ("CONFIRMED_BREAKOUT", "EARLY_SETUP"):
            return None
        # The old SignalDecision does not carry the regime; attach it for the harness.
        decision.regime = regime
        return decision
