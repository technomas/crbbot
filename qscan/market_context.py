"""BTC regime with volatility-normalised thresholds + universe breadth."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from qscan import indicators as ind
from qscan.config import Config


def btc_context(df4: pd.DataFrame, df1: pd.DataFrame, cfg: Config) -> dict[str, Any]:
    if df4 is None or df4.empty or len(df4) < 60:
        return {"regime": "UNKNOWN", "risk_multiplier": 0.0, "reason": "insufficient BTC 4h data"}

    h, l, c = (df4[k].to_numpy(float) for k in ("high", "low", "close"))
    a = ind.atr(h, l, c, cfg.int("features.atr_period"))
    atr_pct = float(a[-1] / c[-1] * 100.0) if np.isfinite(a[-1]) and c[-1] > 0 else None
    e50, e200 = ind.ema(c, 50), ind.ema(c, min(200, len(c) // 2))
    d = ind.adx(h, l, c, cfg.int("features.adx_period"))
    er = ind.efficiency_ratio(c, cfg.int("features.er_period"))

    ret24 = float((c[-1] / c[-7] - 1.0) * 100.0) if len(c) >= 7 and c[-7] > 0 else None
    # Normalise the move by BTC's own volatility instead of a fixed 3% rule.
    norm = (ret24 / atr_pct) if (ret24 is not None and atr_pct and atr_pct > 0) else None

    hi = float(np.max(c[-min(len(c), 180):]))
    dd = float((c[-1] / hi - 1.0) * 100.0) if hi > 0 else None

    up = bool(np.isfinite(e50[-1]) and np.isfinite(e200[-1]) and c[-1] > e50[-1] > e200[-1])
    down = bool(np.isfinite(e50[-1]) and np.isfinite(e200[-1]) and c[-1] < e50[-1] < e200[-1])

    bear_thr = cfg.num("context.bear_ret_atr")
    bull_thr = cfg.num("context.bull_ret_atr")
    if down and norm is not None and norm <= bear_thr:
        regime, mult = "STRONG_RISK_OFF", 0.0
    elif down:
        regime, mult = "RISK_OFF", 0.45
    elif up and norm is not None and norm >= bull_thr:
        regime, mult = "STRONG_RISK_ON", 1.0
    elif up:
        regime, mult = "RISK_ON", 0.85
    else:
        regime, mult = "NEUTRAL", 0.65

    return {
        "regime": regime,
        "risk_multiplier": mult,
        "btc_close": float(c[-1]),
        "btc_atr_pct_4h": atr_pct,
        "btc_atr_pct_percentile": ind.percentile_rank(a / c * 100.0, cfg.int("context.vol_window")),
        "btc_ret_24h_pct": ret24,
        "btc_ret_24h_in_atr": norm,
        "btc_drawdown_pct": dd,
        "btc_adx_4h": float(d["adx"][-1]) if np.isfinite(d["adx"][-1]) else None,
        "btc_er_4h": float(er[-1]) if np.isfinite(er[-1]) else None,
        "btc_ema_stack_up": up,
        "btc_ema_stack_down": down,
        "btc_last_ts": int(df4["ts"].iloc[-1]),
    }


def breadth(features: list[dict[str, Any]]) -> dict[str, Any]:
    """Market participation computed from the same closed-candle snapshots."""
    if not features:
        return {"n": 0, "pct_above_ema_slow": None, "median_rs_pct": None, "pct_squeeze": None}
    above = [f["above_ema_slow"] for f in features if f.get("above_ema_slow") is not None]
    rs = [f["rs_vs_btc_pct"] for f in features if f.get("rs_vs_btc_pct") is not None]
    sq = [bool(f.get("squeeze_on")) for f in features if f.get("squeeze_on") is not None]
    return {
        "n": len(features),
        "pct_above_ema_slow": float(np.mean(above) * 100.0) if above else None,
        "median_rs_pct": float(np.median(rs)) if rs else None,
        "pct_squeeze": float(np.mean(sq) * 100.0) if sq else None,
    }
