"""
Signal state persistence and deduplication.
"""

from __future__ import annotations

import json
import os
import time
from typing import Dict


def load_state(path: str, window_seconds: int | None = None) -> Dict[str, float]:
    """Load state from JSON file and optionally prune old entries."""
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}

    if not isinstance(data, dict):
        return {}
    if window_seconds is None:
        return {str(key): float(ts) for key, ts in data.items() if isinstance(ts, (int, float))}

    now = time.time()
    return {
        key: ts
        for key, ts in data.items()
        if isinstance(ts, (int, float)) and now - float(ts) < window_seconds
    }


def save_state(path: str, state: Dict[str, float]) -> None:
    """Save state to JSON file."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp_path, path)


def dedup_key(symbol: str, action: str, trigger_price: object | None = None) -> str:
    """Return a stable per-symbol/action key; trigger_price is kept for API compatibility.

    A changing candle timestamp or price must not bypass the configured cooldown.
    """
    return f"{symbol}:{action}"


def is_due(state: Dict[str, float], key: str, window_seconds: int) -> bool:
    """Check if key is due for sending again."""
    ts = state.get(key)
    if ts is None:
        return True
    return time.time() - float(ts) >= window_seconds


def mark_sent(state: Dict[str, float], key: str) -> None:
    """Mark key as sent now."""
    state[key] = time.time()