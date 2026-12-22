"""Strict, schema-validated configuration.

Design rule: a missing or out-of-range key is a hard error at load time.
Silent defaults were a root cause of bugs in the legacy system.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_NUM, _INT, _STR, _BOOL, _LIST = "num", "int", "str", "bool", "list"

# dotted key -> (kind, minimum, maximum)
SCHEMA: dict[str, tuple[str, float | None, float | None]] = {
    "exchange.base_url": (_STR, None, None),
    "exchange.timeout_s": (_NUM, 1.0, 120.0),
    "exchange.max_retries": (_INT, 0, 10),
    "exchange.backoff_s": (_NUM, 0.05, 30.0),
    "exchange.rate_limit_rps": (_NUM, 0.5, 50.0),
    "exchange.max_workers": (_INT, 1, 32),
    "exchange.kline_limit": (_INT, 100, 1000),
    "exchange.depth_limit": (_INT, 5, 1000),
    "exchange.aggtrades_limit": (_INT, 50, 1000),
    "exchange.server_time_sync": (_BOOL, None, None),
    "quality.min_bars_1h": (_INT, 210, 1000),
    "quality.min_bars_4h": (_INT, 60, 1000),
    "quality.max_gap_bars": (_INT, 0, 20),
    "quality.max_stale_bars": (_INT, 0, 5),
    "quality.max_zero_volume_ratio": (_NUM, 0.0, 0.5),
    "quality.min_history_hours": (_INT, 24, 20000),
    "universe.quote_asset": (_STR, None, None),
    "universe.min_quote_volume_24h": (_NUM, 0.0, 1e12),
    "universe.max_spread_pct": (_NUM, 0.01, 10.0),
    "universe.top_n": (_INT, 1, 2000),
    "universe.min_price": (_NUM, 0.0, 1e9),
    "universe.exclude_leveraged": (_BOOL, None, None),
    "universe.exclude_bases": (_LIST, None, None),
    "features.atr_period": (_INT, 2, 100),
    "features.rsi_period": (_INT, 2, 100),
    "features.adx_period": (_INT, 2, 100),
    "features.ema_fast": (_INT, 2, 200),
    "features.ema_slow": (_INT, 3, 400),
    "features.ema_trend": (_INT, 10, 500),
    "features.bb_period": (_INT, 5, 200),
    "features.bb_k": (_NUM, 0.5, 5.0),
    "features.kc_period": (_INT, 5, 200),
    "features.kc_mult": (_NUM, 0.5, 5.0),
    "features.er_period": (_INT, 3, 200),
    "features.slope_window": (_INT, 5, 300),
    "features.pivot_k": (_INT, 1, 15),
    "features.level_tol_atr": (_NUM, 0.05, 3.0),
    "features.level_lookback": (_INT, 30, 1000),
    "features.rvol_window": (_INT, 5, 200),
    "features.percentile_window": (_INT, 30, 1000),
    "features.rs_window": (_INT, 6, 500),
    "features.beta_window": (_INT, 30, 1000),
    "features.profile_bins": (_INT, 8, 400),
    "features.profile_lookback": (_INT, 30, 1000),
    "features.value_area_pct": (_NUM, 0.3, 0.95),
    "features.absorption_window": (_INT, 4, 100),
    "features.sweep_lookback": (_INT, 2, 50),
    "context.btc_symbol": (_STR, None, None),
    "context.bear_ret_atr": (_NUM, -20.0, 0.0),
    "context.bull_ret_atr": (_NUM, 0.0, 20.0),
    "context.vol_window": (_INT, 30, 1000),
    "micro.book_band_pct": (_NUM, 0.05, 10.0),
    "micro.probe_notional_usd": (_NUM, 1.0, 1e7),
    "micro.large_trade_quantile": (_NUM, 0.5, 0.999),
    "micro.min_trade_coverage_s": (_INT, 0, 86400),
    "runtime.dry_run": (_BOOL, None, None),
    "runtime.log_level": (_STR, None, None),
}


class ConfigError(ValueError):
    """Raised when configuration is missing, malformed, or out of range."""


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten(v, key))
            else:
                out[key] = v
    return out


class Config:
    """Read-only validated configuration with strict dotted access."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._raw = data
        self._flat = _flatten(data)
        self._validate()

    def _validate(self) -> None:
        errors: list[str] = []
        for key, (kind, lo, hi) in SCHEMA.items():
            if key not in self._flat:
                errors.append(f"missing key: {key}")
                continue
            v = self._flat[key]
            if kind == _BOOL:
                if not isinstance(v, bool):
                    errors.append(f"{key}: expected bool, got {type(v).__name__}")
            elif kind == _STR:
                if not isinstance(v, str) or not v:
                    errors.append(f"{key}: expected non-empty str")
            elif kind == _LIST:
                if not isinstance(v, list):
                    errors.append(f"{key}: expected list")
            elif kind in (_NUM, _INT):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    errors.append(f"{key}: expected number")
                    continue
                if kind == _INT and not float(v).is_integer():
                    errors.append(f"{key}: expected integer")
                if lo is not None and v < lo:
                    errors.append(f"{key}: {v} < minimum {lo}")
                if hi is not None and v > hi:
                    errors.append(f"{key}: {v} > maximum {hi}")
        if errors:
            raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))

        if self._flat["features.ema_fast"] >= self._flat["features.ema_slow"]:
            raise ConfigError("features.ema_fast must be < features.ema_slow")
        if self._flat["features.ema_slow"] >= self._flat["features.ema_trend"]:
            raise ConfigError("features.ema_slow must be < features.ema_trend")
        if self._flat["quality.min_bars_1h"] <= self._flat["features.ema_trend"]:
            raise ConfigError("quality.min_bars_1h must exceed features.ema_trend (EMA warm-up)")

    def get(self, key: str) -> Any:
        if key not in self._flat:
            raise ConfigError(f"Unknown configuration key: {key}")
        return self._flat[key]

    def num(self, key: str) -> float:
        return float(self.get(key))

    def int(self, key: str) -> int:
        return int(self.get(key))

    def bool(self, key: str) -> bool:
        return bool(self.get(key))

    def str(self, key: str) -> str:
        return str(self.get(key))

    def list(self, key: str) -> list[Any]:
        return list(self.get(key))

    @property
    def raw(self) -> dict[str, Any]:
        return self._raw


def load_config(path: str | Path = "config/settings.json") -> Config:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"Configuration file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Malformed JSON in {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Configuration root must be a JSON object")
    return Config(data)
