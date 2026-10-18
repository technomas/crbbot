"""Tests for state persistence and deduplication."""

import time

from src.state import dedup_key, is_due, load_state, mark_sent, save_state


def test_state_roundtrip(tmp_path):
    path = str(tmp_path / "state.json")

    state = load_state(path)
    key = dedup_key("XYZ/USDT", "CONFIRMED_BREAKOUT", 1.2345)

    assert is_due(state, key, 3600)

    mark_sent(state, key)
    save_state(path, state)

    loaded = load_state(path, window_seconds=3600)
    assert not is_due(loaded, key, 3600)


def test_old_state_pruned(tmp_path):
    path = str(tmp_path / "state.json")

    state = {"old_key": time.time() - 999999}
    save_state(path, state)

    loaded = load_state(path, window_seconds=3600)
    assert loaded == {}

def test_dedup_key_is_stable_across_hourly_candles():
    first = dedup_key("XYZ/USDT", "EARLY_SETUP", "2026-10-18T20:00:00Z")
    second = dedup_key("XYZ/USDT", "EARLY_SETUP", "2026-10-18T21:00:00Z")
    assert first == second


def test_different_actions_have_independent_cooldowns():
    early = dedup_key("XYZ/USDT", "EARLY_SETUP", "candle-a")
    breakout = dedup_key("XYZ/USDT", "CONFIRMED_BREAKOUT", "candle-b")
    assert early != breakout
