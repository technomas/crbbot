import json
import os
from datetime import datetime, timedelta
from typing import Dict, Optional
from src.config import settings
from src.logger import logger
from pathlib import Path

class StateManager:
    def __init__(self, state_file: str = None):
        self.state_file = state_file or settings.state_file_path
        self.state: Dict[str, dict] = {}
        self._load_state()

    def _load_state(self):
        """Loads state from file. Handles corruption gracefully."""
        try:
            if os.path.exists(self.state_file):
                with open(self.state_file, 'r') as f:
                    self.state = json.load(f)
                logger.debug(f"[STATE] Loaded {len(self.state)} entries from state file.")
            else:
                self.state = {}
                logger.debug("[STATE] No state file found. Starting fresh.")
        except (json.JSONDecodeError, IOError) as e:
            logger.warning(f"[STATE] State file corrupted or unreadable: {e}. Starting fresh.")
            self.state = {}

    def _save_state(self):
        """Saves state to file."""
        try:
            Path(self.state_file).parent.mkdir(parents=True, exist_ok=True)
            with open(self.state_file, 'w') as f:
                json.dump(self.state, f, indent=2, default=str)
        except IOError as e:
            logger.error(f"[STATE] Failed to save state: {e}")

    def _cleanup_old_entries(self, max_age_hours: int = 48):
        """Removes entries older than max_age_hours."""
        cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
        keys_to_remove = []
        for symbol, data in self.state.items():
            try:
                last_sent = datetime.fromisoformat(data.get("last_sent_time", "2000-01-01"))
                if last_sent < cutoff:
                    keys_to_remove.append(symbol)
            except (ValueError, TypeError):
                keys_to_remove.append(symbol)

        for key in keys_to_remove:
            del self.state[key]

        if keys_to_remove:
            logger.debug(f"[STATE] Cleaned up {len(keys_to_remove)} old entries.")

    def should_send_signal(self, symbol: str, signal_type: str, cooldown_hours: int = 4) -> bool:
        """
        Checks if a signal should be sent based on cooldown.
        Returns True if signal should be sent, False if in cooldown.
        """
        self._cleanup_old_entries()

        entry = self.state.get(symbol)
        if not entry:
            return True

        last_sent_time = entry.get("last_sent_time")
        last_signal_type = entry.get("signal_type")

        if not last_sent_time:
            return True

        try:
            last_sent = datetime.fromisoformat(last_sent_time)
            elapsed = datetime.utcnow() - last_sent

            # Same signal type: enforce cooldown
            if last_signal_type == signal_type and elapsed < timedelta(hours=cooldown_hours):
                logger.debug(f"[STATE] {symbol} in cooldown for {signal_type}. Skipping.")
                return False

            # Different signal type (e.g., upgraded from WATCH to CONFIRMED): allow
            if last_signal_type != signal_type:
                return True

            return elapsed >= timedelta(hours=cooldown_hours)

        except (ValueError, TypeError):
            return True

    def record_signal_sent(self, symbol: str, signal_type: str):
        """Records that a signal was sent."""
        self.state[symbol] = {
            "last_sent_time": datetime.utcnow().isoformat(),
            "signal_type": signal_type,
            "count": self.state.get(symbol, {}).get("count", 0) + 1,
        }
        self._save_state()
        logger.info(f"[STATE] Recorded signal for {symbol} ({signal_type})")

    def get_signal_count(self, symbol: str) -> int:
        """Returns how many signals were sent for this symbol."""
        return self.state.get(symbol, {}).get("count", 0)
