"""Market regime detection from BTC (primary) and ETH (confirmation).

Five classes are produced: STRONG_BULL, BULL, SIDEWAYS, BEAR, STRONG_BEAR.
Returns are normalised by ATR so thresholds adapt to volatility.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from scanner import indicators as ind
from scanner.config import Config
from scanner.exchange import tf_ms
from scanner.models import MarketRegime


class RegimeEngine:
    def __init__(self, btc_4h: pd.DataFrame | None, eth_4h: pd.DataFrame | None, cfg: Config):
        self.cfg = cfg
        self._btc = self._prepare(btc_4h, "4h")
        self._eth = self._prepare(eth_4h, "4h")

    def _prepare(self, df: pd.DataFrame | None, tf: str) -> dict[str, Any] | None:
        if df is None or df.empty or len(df) < 60:
            return None
        d = df.sort_values("ts").reset_index(drop=True)
        h, l, c = d["high"].to_numpy(float), d["low"].to_numpy(float), d["close"].to_numpy(float)
        close_time = (d["close_time"].to_numpy(np.int64) if "close_time" in d
                      else d["ts"].to_numpy(np.int64) + tf_ms(tf) - 1)
        return {
            "ts": d["ts"].to_numpy(np.int64), "close_time": close_time, "close": c,
            "ema50": ind.ema(c, 50), "ema200": ind.ema(c, min(200, max(50, len(c)))),
            "atr": ind.atr(h, l, c, self.cfg.integer("features.atr_period")),
            "adx": ind.adx(h, l, c, self.cfg.integer("features.adx_period"))["adx"],
            "structure_pivots": None,
        }

    def _score(self, data: dict[str, Any] | None, asof_ms: int) -> dict[str, Any] | None:
        if data is None:
            return None
        idx = int(np.searchsorted(data["close_time"], int(asof_ms), side="right")) - 1
        if idx < 30:
            return None
        close = float(data["close"][idx])
        e50 = float(data["ema50"][idx]) if np.isfinite(data["ema50"][idx]) else None
        e200 = float(data["ema200"][idx]) if np.isfinite(data["ema200"][idx]) else None
        atr_v = float(data["atr"][idx]) if np.isfinite(data["atr"][idx]) else None
        adx_v = float(data["adx"][idx]) if np.isfinite(data["adx"][idx]) else None
        if e50 is None or atr_v is None or atr_v <= 0:
            return None
        ret24 = (close / float(data["close"][idx - 6]) - 1.0) if idx >= 6 else 0.0
        ret24_atr = (close - float(data["close"][idx - 6])) / atr_v if idx >= 6 else 0.0
        score = 0.0
        reasons: list[str] = []
        score += 1.5 if close > e50 else -1.5
        reasons.append("close>EMA50" if close > e50 else "close<EMA50")
        if e200 is not None:
            score += 1.0 if e50 > e200 else -1.0
            reasons.append("EMA50>EMA200" if e50 > e200 else "EMA50<EMA200")
            score += 0.5 if close > e200 else -0.5
        threshold = self.cfg.num("regime.atr_return_threshold")
        normalised = float(np.clip(ret24_atr / max(threshold, 0.1), -1.0, 1.0) * 1.5)
        score += normalised
        reasons.append(f"24h return={ret24 * 100:.2f}% ({ret24_atr:.2f} ATR)")
        adx_min = self.cfg.num("regime.adx_trend_threshold")
        strength = float(np.clip((adx_v or 0.0) / max(2.0 * adx_min, 1.0), 0.0, 1.0))
        score *= (0.75 + 0.5 * strength)
        return {"score": float(score), "ret24_pct": ret24 * 100.0, "ret24_atr": float(ret24_atr),
                "adx": adx_v, "close": close, "ema50": e50, "ema200": e200, "reasons": reasons,
                "idx": idx}

    def regime_at(self, asof_ms: int) -> tuple[MarketRegime, dict[str, Any]]:
        btc = self._score(self._btc, asof_ms)
        eth = self._score(self._eth, asof_ms)
        if btc is None:
            return MarketRegime.UNKNOWN, {"reason": "insufficient BTC 4h data", "btc": None, "eth": eth}
        score = btc["score"]
        if eth is not None:
            score = 0.65 * score + 0.35 * eth["score"]
        if score >= 2.4:
            regime = MarketRegime.STRONG_BULL
        elif score >= 0.8:
            regime = MarketRegime.BULL
        elif score <= -2.4:
            regime = MarketRegime.STRONG_BEAR
        elif score <= -0.8:
            regime = MarketRegime.BEAR
        else:
            regime = MarketRegime.SIDEWAYS
        detail = {"composite_score": round(float(score), 3), "btc": btc, "eth": eth,
                  "reasons": (btc.get("reasons") or []) + (eth.get("reasons") or [])}
        return regime, detail
