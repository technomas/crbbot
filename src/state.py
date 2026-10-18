"""Signal-state persistence and cooldown-based deduplication."""
from __future__ import annotations

import json
import os
import time
from typing import Dict


def load_state(path: str, window_seconds: int | None = None) -> Dict[str, float]:
    """Load cooldown timestamps and prune expired entries."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    now = time.time()
    result: Dict[str, float] = {}
    for key, value in data.items():
        if not isinstance(value, (int, float)):
            continue
        stamp = float(value)
        if window_seconds is None or now - stamp < window_seconds:
            result[str(key)] = stamp
    return result


def save_state(path: str, state: Dict[str, float]) -> None:
    """Write state atomically to avoid a partial JSON state after interruption."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp_path, path)


def dedup_key(symbol: str, action: str, trigger_price: object = None) -> str:
    """Stable key by symbol/action; trigger/candle price must not bypass the cooldown.

    `trigger_price` remains an ignored compatibility argument for older callers/tests.
    """
    return f"{symbol}:{action}"


def is_due(state: Dict[str, float], key: str, window_seconds: int) -> bool:
    stamp = state.get(key)
    if stamp is None:
        return True
    return time.time() - float(stamp) >= window_seconds


def mark_sent(state: Dict[str, float], key: str) -> None:
    state[key] = time.time()
