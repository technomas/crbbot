"""Configuration loading, validation, and typed dotted access."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


class ConfigError(ValueError):
    """Raised when the settings file is missing or malformed."""


class Config:
    """Read-only settings wrapper with strict dotted-key access."""

    def __init__(self, data: dict[str, Any]):
        if not isinstance(data, dict):
            raise ConfigError("Settings root must be a JSON object")
        self._raw = data
        self._flat: dict[str, Any] = {}
        self._flatten(data)
        self._validate()

    def _flatten(self, obj: Any, prefix: str = "") -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                full = f"{prefix}.{key}" if prefix else str(key)
                if isinstance(value, dict):
                    self._flat[full] = value
                    self._flatten(value, full)
                else:
                    self._flat[full] = value

    def _validate(self) -> None:
        required = [
            "exchange.base_url", "exchange.rate_limit_rps", "exchange.kline_limit",
            "quality.min_bars.1h", "quality.min_bars.4h", "quality.min_bars.1d",
            "universe.quote_asset", "universe.min_quote_volume_24h", "universe.top_n",
            "features.atr_period", "features.ema_fast", "features.ema_slow",
            "strategy.min_rvol_breakout", "strategy.max_runup_from_swing_pct",
            "scoring.base_weights", "scoring.grades", "scoring.regime_profiles",
            "risk.fee_pct", "risk.slippage_pct", "risk.min_rr_net_buy",
            "state.db_path", "runtime.allow_send",
        ]
        missing = [k for k in required if k not in self._flat]
        if missing:
            raise ConfigError("Missing settings: " + ", ".join(missing))
        weights = self._flat["scoring.base_weights"]
        if not isinstance(weights, dict) or not weights:
            raise ConfigError("scoring.base_weights must be a non-empty object")
        total = sum(float(v) for v in weights.values())
        if abs(total - 1.0) > 1e-6:
            raise ConfigError(f"scoring.base_weights must sum to 1.0 (got {total})")
        if float(self._flat["features.ema_fast"]) >= float(self._flat["features.ema_slow"]):
            raise ConfigError("features.ema_fast must be < features.ema_slow")
        if float(self._flat["risk.fee_pct"]) < 0 or float(self._flat["risk.slippage_pct"]) < 0:
            raise ConfigError("risk fee and slippage must be non-negative")
        for key in ("quality.min_bars", "quality.max_gap_bars", "quality.max_stale_bars"):
            if not isinstance(self._flat[key], dict):
                raise ConfigError(f"{key} must be an object keyed by timeframe")
        if float(self._flat["exchange.rate_limit_rps"]) <= 0:
            raise ConfigError("exchange.rate_limit_rps must be > 0")
        for key in ("runtime.allow_send", "runtime.send_watchlist"):
            if key in self._flat and not isinstance(self._flat[key], bool):
                raise ConfigError(f"{key} must be a JSON boolean")
        for key in ("risk.fee_pct", "risk.slippage_pct"):
            value = float(self._flat[key])
            if not math.isfinite(value) or not 0 <= value < 100:
                raise ConfigError(f"{key} must be finite and in [0, 100)")
        for key in ("universe.top_n", "exchange.kline_limit"):
            if int(self._flat[key]) <= 0:
                raise ConfigError(f"{key} must be > 0")
        if float(self._flat["risk.min_rr_net_buy"]) <= 0:
            raise ConfigError("risk.min_rr_net_buy must be > 0")

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._flat:
            return self._flat[key]
        if default is not None:
            return default
        raise ConfigError(f"Unknown settings key: {key}")

    def num(self, key: str) -> float:
        return float(self.get(key))

    def integer(self, key: str) -> int:
        return int(self.get(key))

    def boolean(self, key: str) -> bool:
        return bool(self.get(key))

    def text(self, key: str) -> str:
        return str(self.get(key))

    @property
    def raw(self) -> dict[str, Any]:
        return self._raw


def load_config(path: str | Path = "config/settings.json") -> Config:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"Settings file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Malformed JSON in {p}: {exc}") from exc
    return Config(data)


def load_env() -> None:
    """Load .env if present. Real environment variables win."""
    load_dotenv(override=False)


def get_secret(name: str, default: str = "") -> str:
    return os.getenv(name, default)
