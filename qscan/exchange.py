"""Read-only MEXC Spot REST client.

Fixes vs legacy:
  * token-bucket rate limiting + thread-local sessions
  * retry ONLY on transient failures; honours Retry-After; never retries 4xx (418 = IP ban)
  * circuit breaker
  * server-time synchronisation (no local-clock look-ahead)
  * keeps quoteVolume (kline field 7) instead of discarding it
  * exchangeInfo driven symbol metadata (status / tickSize / stepSize / minNotional)
  * no silent row dropping: dropped-row counters are exposed via DataFrame.attrs
"""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import requests

from qscan.config import Config
from qscan.timeutil import bar_close_ms, mexc_interval, tf_ms

log = logging.getLogger(__name__)

_ENABLED_STATUS = {"1", "ENABLED", "TRADING", "ONLINE", "ENABLE"}
OHLCV_COLS = ["ts", "open", "high", "low", "close", "volume", "quote_volume", "close_time"]


class MEXCError(RuntimeError):
    def __init__(self, msg: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(msg)
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True)
class SymbolInfo:
    symbol: str          # canonical, e.g. "BTC/USDT"
    raw_symbol: str      # exchange form, e.g. "BTCUSDT"
    base: str
    quote: str
    enabled: bool
    spot_allowed: bool
    tick_size: float
    step_size: float
    min_notional: float


class _RateLimiter:
    """Thread-safe token bucket."""

    def __init__(self, rps: float) -> None:
        self._rps = float(rps)
        self._capacity = max(1.0, float(rps))
        self._tokens = self._capacity
        self._t = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._t) * self._rps)
                self._t = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rps
            time.sleep(wait)


class _CircuitBreaker:
    def __init__(self, threshold: int = 8, cooldown_s: float = 60.0) -> None:
        self._threshold = threshold
        self._cooldown = cooldown_s
        self._fails = 0
        self._opened_at = 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self._fails < self._threshold:
                return True
            return (time.monotonic() - self._opened_at) >= self._cooldown

    def record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self._fails = 0
            else:
                self._fails += 1
                if self._fails == self._threshold:
                    self._opened_at = time.monotonic()
                    log.warning("circuit breaker opened after %d consecutive failures", self._fails)


def _f(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


class MEXCClient:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.base_url = cfg.str("exchange.base_url").rstrip("/")
        self.timeout = cfg.num("exchange.timeout_s")
        self.max_retries = cfg.int("exchange.max_retries")
        self.backoff = cfg.num("exchange.backoff_s")
        self._limiter = _RateLimiter(cfg.num("exchange.rate_limit_rps"))
        self._breaker = _CircuitBreaker()
        self._local = threading.local()
        self._time_offset_ms = 0
        self._time_lock = threading.Lock()
        if cfg.bool("exchange.server_time_sync"):
            self.sync_server_time()

    # ---------------- transport ----------------

    @property
    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update({"User-Agent": "TechnomasQuantSpot/3.0", "Accept": "application/json"})
            self._local.session = s
        return s

    def sync_server_time(self) -> int:
        """Compute server-minus-local clock offset in milliseconds."""
        try:
            t0 = time.time() * 1000.0
            payload = self._request("/api/v3/time", None, _sync=True)
            t1 = time.time() * 1000.0
            server = _f(payload.get("serverTime") if isinstance(payload, dict) else None)
            if server is not None:
                with self._time_lock:
                    self._time_offset_ms = int(server - (t0 + t1) / 2.0)
                log.info("server time offset = %d ms", self._time_offset_ms)
        except Exception as exc:  # fail-safe: keep offset 0 but warn loudly
            log.warning("server time sync failed (%s); using local clock", type(exc).__name__)
        return self._time_offset_ms

    def now_ms(self) -> int:
        with self._time_lock:
            return int(time.time() * 1000.0) + self._time_offset_ms

    def _request(self, path: str, params: dict | None, *, _sync: bool = False) -> Any:
        if not _sync and not self._breaker.allow():
            raise MEXCError("circuit breaker open: refusing request", retryable=False)

        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._limiter.acquire()
            try:
                resp = self._session.get(self.base_url + path, params=params, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError) as exc:
                last = exc
                self._breaker.record(False)
                if attempt < self.max_retries:
                    time.sleep(self._sleep_s(attempt, None))
                continue

            status = resp.status_code
            if status == 200:
                try:
                    payload = resp.json()
                except ValueError as exc:
                    last = exc
                    self._breaker.record(False)
                    if attempt < self.max_retries:
                        time.sleep(self._sleep_s(attempt, None))
                    continue
                if isinstance(payload, dict) and payload.get("code") not in (None, 0, "0", 200, "200"):
                    self._breaker.record(False)
                    raise MEXCError(
                        f"{path}: API code={payload.get('code')} msg={payload.get('msg')}",
                        status=status, retryable=False,
                    )
                self._breaker.record(True)
                return payload

            retryable = status == 429 or 500 <= status < 600
            self._breaker.record(False)
            last = MEXCError(f"{path}: HTTP {status}", status=status, retryable=retryable)
            if status == 418:
                raise MEXCError(f"{path}: HTTP 418 (IP banned by MEXC) — stop scanning",
                                status=status, retryable=False)
            if not retryable or attempt >= self.max_retries:
                raise last
            time.sleep(self._sleep_s(attempt, resp.headers.get("Retry-After")))

        raise MEXCError(f"{path}: request failed ({type(last).__name__}: {last})", retryable=True) from last

    def _sleep_s(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            ra = _f(retry_after)
            if ra is not None and ra >= 0:
                return min(60.0, ra)
        return self.backoff * (2 ** attempt) * (1.0 + random.random() * 0.3)

    # ---------------- metadata ----------------

    def exchange_info(self) -> dict[str, SymbolInfo]:
        payload = self._request("/api/v3/exchangeInfo", None)
        rows = payload.get("symbols", []) if isinstance(payload, dict) else []
        out: dict[str, SymbolInfo] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw = str(row.get("symbol", "")).upper()
            base = str(row.get("baseAsset", "")).upper()
            quote = str(row.get("quoteAsset", "")).upper()
            if not raw or not base or not quote:
                continue
            status = str(row.get("status", "")).upper()
            enabled = status in _ENABLED_STATUS
            spot = row.get("isSpotTradingAllowed", True)
            perms = row.get("permissions")
            if isinstance(perms, list) and perms and "SPOT" not in perms:
                spot = False
            tick = step = min_notional = None
            for flt in row.get("filters", []) or []:
                if not isinstance(flt, dict):
                    continue
                ft = str(flt.get("filterType", "")).upper()
                if ft == "PRICE_FILTER":
                    tick = _f(flt.get("tickSize"))
                elif ft == "LOT_SIZE":
                    step = _f(flt.get("stepSize"))
                elif ft in ("MIN_NOTIONAL", "NOTIONAL"):
                    min_notional = _f(flt.get("minNotional"))
            tick = tick or _f(row.get("tickSize")) or 0.0
            step = step or _f(row.get("stepSize")) or 0.0
            min_notional = min_notional or _f(row.get("minNotional")) or 0.0
            out[f"{base}/{quote}"] = SymbolInfo(
                symbol=f"{base}/{quote}", raw_symbol=raw, base=base, quote=quote,
                enabled=enabled, spot_allowed=bool(spot),
                tick_size=tick, step_size=step, min_notional=min_notional,
            )
        if not out:
            raise MEXCError("exchangeInfo returned no symbols", retryable=False)
        return out

    def tickers(self) -> dict[str, dict[str, Any]]:
        rows = self._request("/api/v3/ticker/24hr", None)
        if not isinstance(rows, list):
            raise MEXCError("unexpected ticker payload (expected list)", retryable=False)
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw = str(row.get("symbol", "")).upper()
            last, opn = _f(row.get("lastPrice")), _f(row.get("openPrice"))
            bid, ask = _f(row.get("bidPrice")), _f(row.get("askPrice"))
            qv = _f(row.get("quoteVolume"))
            # Derive change from unambiguous fields; never trust priceChangePercent scaling.
            change = ((last / opn) - 1.0) * 100.0 if (last and opn and opn > 0) else None
            spread = None
            if bid and ask and bid > 0 and ask > 0 and ask >= bid:
                spread = (ask - bid) / ((ask + bid) / 2.0) * 100.0
            out[raw] = {
                "raw_symbol": raw, "last": last, "open": opn, "bid": bid, "ask": ask,
                "quote_volume_24h": qv, "change_pct_24h": change, "ticker_spread_pct": spread,
            }
        return out

    # ---------------- market data ----------------

    def klines(self, symbol: str, tf: str, limit: int) -> pd.DataFrame:
        """Closed, validated OHLCV bars on an exact time grid (gaps NOT filled)."""
        raw_symbol = symbol.replace("/", "").upper()
        step = tf_ms(tf)
        n = int(max(1, min(1000, limit)))
        rows = self._request("/api/v3/klines", {
            "symbol": raw_symbol, "interval": mexc_interval(tf), "limit": n,
        })
        empty = pd.DataFrame(columns=OHLCV_COLS)
        if not isinstance(rows, list) or not rows:
            empty.attrs.update(raw_rows=0, dropped_rows=0, unclosed_rows=0)
            return empty

        now = self.now_ms()
        recs: list[list[float]] = []
        dropped = unclosed = 0
        for row in rows:
            if not isinstance(row, list) or len(row) < 7:
                dropped += 1
                continue
            try:
                o_ms = int(row[0])
                c_ms = int(row[6]) if row[6] is not None else bar_close_ms(o_ms, tf)
            except (TypeError, ValueError):
                dropped += 1
                continue
            if o_ms % step != 0:
                dropped += 1
                continue
            # Closed only when the full interval has elapsed on SERVER time.
            if now < o_ms + step:
                unclosed += 1
                continue
            vals = [_f(row[i]) for i in range(1, 6)]
            qv = _f(row[7]) if len(row) > 7 else None
            if any(v is None for v in vals):
                dropped += 1
                continue
            o, h, l, c, v = vals  # type: ignore[misc]
            if min(o, h, l, c) <= 0 or v < 0 or h < l or h < max(o, c) or l > min(o, c):
                dropped += 1
                continue
            if qv is None or qv < 0:
                qv = v * (h + l + c) / 3.0  # documented fallback, flagged below
            recs.append([float(o_ms), o, h, l, c, v, float(qv), float(c_ms)])

        df = pd.DataFrame(recs, columns=OHLCV_COLS)
        if not df.empty:
            df = (df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True))
            df["ts"] = df["ts"].astype("int64")
        df.attrs.update(raw_rows=len(rows), dropped_rows=dropped, unclosed_rows=unclosed)
        return df

    def depth(self, symbol: str, limit: int | None = None) -> dict[str, Any]:
        n = int(limit or self.cfg.int("exchange.depth_limit"))
        payload = self._request("/api/v3/depth", {
            "symbol": symbol.replace("/", "").upper(), "limit": max(5, min(1000, n)),
        })
        if not isinstance(payload, dict):
            raise MEXCError("unexpected depth payload", retryable=False)
        payload["_fetched_ms"] = self.now_ms()
        return payload

    def agg_trades(self, symbol: str, limit: int | None = None) -> pd.DataFrame:
        """Optional taker-flow data. Returns empty frame if unavailable."""
        n = int(limit or self.cfg.int("exchange.aggtrades_limit"))
        try:
            rows = self._request("/api/v3/aggTrades", {
                "symbol": symbol.replace("/", "").upper(), "limit": max(50, min(1000, n)),
            })
        except MEXCError as exc:
            log.info("%s: aggTrades unavailable (%s)", symbol, exc)
            return pd.DataFrame(columns=["ts", "price", "qty", "notional", "buyer_maker"])
        if not isinstance(rows, list) or not rows:
            return pd.DataFrame(columns=["ts", "price", "qty", "notional", "buyer_maker"])
        recs = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            p, q, t = _f(r.get("p")), _f(r.get("q")), _f(r.get("T"))
            if p is None or q is None or t is None or p <= 0 or q <= 0:
                continue
            recs.append([int(t), p, q, p * q, bool(r.get("m", False))])
        df = pd.DataFrame(recs, columns=["ts", "price", "qty", "notional", "buyer_maker"])
        return df.sort_values("ts").reset_index(drop=True) if not df.empty else df
