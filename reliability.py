"""Production primitives: retry, circuit breaker, deduplication and cooldowns."""
from __future__ import annotations
import hashlib, json, logging, time, os, tempfile
from dataclasses import dataclass
from functools import wraps

log = logging.getLogger(__name__)


def retry(attempts=3, base_delay=0.5, max_delay=8.0, exceptions=(Exception,)):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            for attempt in range(attempts):
                try:
                    return fn(*args, **kwargs)
                except exceptions:
                    if attempt == attempts - 1:
                        raise
                    time.sleep(min(max_delay, base_delay * (2 ** attempt)))
        return wrapped
    return decorator


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold=5, recovery_seconds=60):
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self.failures = 0
        self.opened_at = None

    @property
    def is_open(self):
        return self.opened_at is not None and time.monotonic() - self.opened_at < self.recovery_seconds

    def call(self, fn, *args, **kwargs):
        if self.is_open:
            raise CircuitOpenError("circuit breaker is open")
        try:
            result = fn(*args, **kwargs)
            self.failures = 0
            self.opened_at = None
            return result
        except Exception:
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = time.monotonic()
            raise


class SignalStore:
    """Bounded in-memory store; use a persistent implementation for overlapping jobs."""
    def __init__(self, cooldown_seconds=3600, max_items=5000, clock=time.time, state_path=None):
        self.cooldown_seconds, self.max_items, self.clock = cooldown_seconds, max_items, clock
        self.state_path = state_path
        self._sent = self._load()

    def _load(self):
        if not self.state_path:
            return {}
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                return {str(k): float(v) for k, v in json.load(fh).items()}
        except (OSError, ValueError):
            return {}

    def _persist(self):
        if not self.state_path:
            return
        folder = os.path.dirname(os.path.abspath(self.state_path)) or "."
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".signal-state-", dir=folder, text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._sent, fh)
            os.replace(tmp, self.state_path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    @staticmethod
    def key(signal):
        stable = {k: signal.get(k) for k in ("symbol", "entry", "stop_loss", "tp1", "tp2", "tp3")}
        return hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()

    def already_sent(self, signal):
        now = self.clock()
        return any(k == self.key(signal) and now - t < self.cooldown_seconds for k, t in self._sent.items())

    def mark_sent(self, signal):
        self._sent[self.key(signal)] = self.clock()
        if len(self._sent) > self.max_items:
            oldest = min(self._sent, key=self._sent.get)
            del self._sent[oldest]
        self._persist()

    def clear_expired(self):
        cutoff = self.clock() - self.cooldown_seconds
        self._sent = {k: v for k, v in self._sent.items() if v >= cutoff}
        self._persist()