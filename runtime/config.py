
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
    scan_mode: str = "dynamic"
    min_quote_volume: float = 1_000_000.0
    min_discovery_quote_volume: float = 250_000.0
    liquidity_universe: int = 200
    fast_candidates: int = 45
    final_candidates: int = 5
    fast_candle_limit: int = 48
    min_fast_score: float = 8.0
    max_spread_pct: float = 0.50
    market_blacklist: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")

    @classmethod
    def from_env(cls):
        scan_mode = os.getenv("SCAN_MODE", "dynamic").strip().lower()
        if scan_mode not in {"dynamic", "manual"}:
            raise ValueError("SCAN_MODE must be dynamic or manual")
        blacklist = tuple(
            symbol.strip().upper()
            for symbol in os.getenv(
                "MARKET_BLACKLIST", "BTCUSDT,ETHUSDT"
            ).split(",")
            if symbol.strip()
        )
        return cls(
            _int_env("SCAN_INTERVAL_SECONDS", 1800, 60),
            _int_env("REQUEST_TIMEOUT_SECONDS", 10, 2, 60),
            _int_env("MAX_SYMBOLS_PER_SCAN", 20, 1, 50),
            _int_env("SIGNAL_COOLDOWN_SECONDS", 14400, 0),
            _int_env("SIGNAL_DEDUP_TTL_SECONDS", 86400, 60),
            _int_env("MIN_HISTORY", 300, 100, 2000),
            scan_mode,
            float(os.getenv("MIN_QUOTE_VOLUME", "1000000")),
            float(os.getenv("MIN_DISCOVERY_QUOTE_VOLUME", "250000")),
            _int_env("LIQUIDITY_UNIVERSE", 200, 20, 500),
            _int_env("FAST_CANDIDATES", 45, 10, 100),
            _int_env("FINAL_CANDIDATES", 5, 1, 20),
            _int_env("FAST_CANDLE_LIMIT", 48, 24, 100),
            float(os.getenv("MIN_FAST_SCORE", "8.0")),
            float(os.getenv("MAX_SPREAD_PCT", "0.50")),
            blacklist,
        )
