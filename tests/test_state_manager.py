import pytest
import json
import os
from datetime import datetime, timedelta
from src.services.state import StateManager

@pytest.fixture
def state_file(tmp_path):
    return str(tmp_path / "test_state.json")

def test_should_send_signal_new_symbol(state_file):
    sm = StateManager(state_file=state_file)
    assert sm.should_send_signal("BTCUSDT", "CONFIRMED_SETUP") is True

def test_should_send_signal_cooldown(state_file):
    sm = StateManager(state_file=state_file)
    sm.record_signal_sent("BTCUSDT", "CONFIRMED_SETUP")
    
    # Should be in cooldown
    assert sm.should_send_signal("BTCUSDT", "CONFIRMED_SETUP", cooldown_hours=4) is False
    
    # Different signal type should pass
    assert sm.should_send_signal("BTCUSDT", "EARLY_SETUP", cooldown_hours=4) is True

def test_should_send_signal_expired_cooldown(state_file):
    sm = StateManager(state_file=state_file)
    
    # Manually set old timestamp
    sm.state["BTCUSDT"] = {
        "last_sent_time": (datetime.utcnow() - timedelta(hours=5)).isoformat(),
        "signal_type": "CONFIRMED_SETUP",
        "count": 1
    }
    sm._save_state()
    
    # Should be allowed now
    assert sm.should_send_signal("BTCUSDT", "CONFIRMED_SETUP", cooldown_hours=4) is True

def test_corrupted_state_file(state_file):
    # Write corrupted JSON
    with open(state_file, 'w') as f:
        f.write("{invalid json!!!")
    
    # Should handle gracefully
    sm = StateManager(state_file=state_file)
    assert sm.state == {}
    assert sm.should_send_signal("BTCUSDT", "CONFIRMED_SETUP") is True
