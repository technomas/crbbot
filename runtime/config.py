
from dataclasses import dataclass
import os


def _int_env(name, default, minimum=1, maximum=None):
    value = int(os.getenv(name, str(default)))
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return value


@dataclass(frozen=True)
class RuntimeConfig:
    scan_interval_seconds: int = 1800
    request_timeout_seconds: int = 10
    max_symbols_per_scan: int = 20
    cooldown_seconds: int = 14400
    dedup_ttl_seconds: int = 86400
    min_history: int = 300

    @classmethod
    def from_env(cls):
        return cls(
            _int_env("SCAN_INTERVAL_SECONDS", 1800, 60),
            _int_env("REQUEST_TIMEOUT_SECONDS", 10, 2, 60),
            _int_env("MAX_SYMBOLS_PER_SCAN", 20, 1, 50),
            _int_env("SIGNAL_COOLDOWN_SECONDS", 14400, 0),
            _int_env("SIGNAL_DEDUP_TTL_SECONDS", 86400, 60),
            _int_env("MIN_HISTORY", 300, 100, 2000),
        )
