
from dataclasses import dataclass
import json
import os
import time


@dataclass(frozen=True)
class SignalIdentity:
    symbol: str
    direction: str
    entry: float
    stop_loss: float
    tp1: float
    source_candle: int

    def key(self):
        return (
            f"{self.symbol}|{self.direction}|{self.entry:.12g}|"
            f"{self.stop_loss:.12g}|{self.tp1:.12g}|{self.source_candle}"
        )


class SignalRegistry:
    """Deduplication registry.

    `accept()` reserves a signal. `mark_sent()` commits it as delivered.
    This distinction prevents a failed Telegram send from permanently
    consuming the signal.
    """

    def __init__(self, dedup_ttl_seconds=86400, cooldown_seconds=14400,
                 clock=time.monotonic):
        self.dedup_ttl = dedup_ttl_seconds
        self.cooldown = cooldown_seconds
        self.clock = clock
        self._seen = {}
        self._pending = {}
        self._last_symbol = {}
        self._retryable_pending = set()

    def _purge(self, now):
        for store in (self._seen, self._pending):
            for key, timestamp in list(store.items()):
                if now - timestamp >= self.dedup_ttl:
                    store.pop(key, None)
        for symbol, timestamp in list(self._last_symbol.items()):
            if now - timestamp >= self.cooldown:
                self._last_symbol.pop(symbol, None)

    def is_duplicate(self, identity):
        now = self.clock()
        self._purge(now)
        return identity.key() in self._seen or identity.key() in self._pending

    def in_cooldown(self, symbol):
        last = self._last_symbol.get(symbol)
        return last is not None and self.clock() - last < self.cooldown

    def accept(self, identity):
        now = self.clock()
        self._purge(now)
        key = identity.key()

        # A delivered signal is a hard duplicate.
        if key in self._seen:
            return False

        # A pending signal in the same process is already reserved and must
        # not be duplicated. A pending signal loaded from a previous process
        # represents a failed delivery and is explicitly retryable.
        if key in self._pending:
            if key in self._retryable_pending:
                self._retryable_pending.discard(key)
                self._pending[key] = now
                return True
            return False

        if self.in_cooldown(identity.symbol):
            return False

        self._pending[key] = now
        self._last_symbol[identity.symbol] = now
        return True

    def mark_sent(self, identity):
        now = self.clock()
        key = identity.key()
        self._pending.pop(key, None)
        self._seen[key] = now
        self._last_symbol[identity.symbol] = now


class PersistentSignalRegistry(SignalRegistry):
    """GitHub Actions-safe persistent registry.

    State contains `pending` and `seen`. Pending signals remain retryable after
    a failed Telegram delivery; sent signals become immutable duplicates.
    """

    def __init__(self, path, dedup_ttl_seconds=86400, cooldown_seconds=14400):
        self.path = path
        super().__init__(dedup_ttl_seconds, cooldown_seconds, clock=time.time)
        self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self._seen = {
                str(k): float(v) for k, v in data.get("seen", {}).items()
            }
            self._pending = {
                str(k): float(v) for k, v in data.get("pending", {}).items()
            }
            self._retryable_pending = set(self._pending)
            self._last_symbol = {
                str(k): float(v)
                for k, v in data.get("last_symbol", {}).items()
            }
            self._purge(self.clock())
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError) as exc:
            raise RuntimeError(
                f"Invalid signal state file: {self.path}: {exc}"
            ) from exc

    def _save(self):
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = self.path + ".tmp"
        data = {
            "version": 2,
            "seen": self._seen,
            "pending": self._pending,
            "last_symbol": self._last_symbol,
        }
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, sort_keys=True, indent=2)
        os.replace(tmp, self.path)

    def accept(self, identity):
        accepted = super().accept(identity)
        if accepted:
            self._save()
        return accepted

    def mark_sent(self, identity):
        super().mark_sent(identity)
        self._save()
