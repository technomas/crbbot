"""Read-only MEXC Spot public REST client.

No API keys, no account endpoints, and no order execution.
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

from scanner.config import Config

log = logging.getLogger(__name__)

TIMEFRAME_MS = {
    "1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000,
    "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000,
}
MEXC_INTERVAL = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "60m", "4h": "4h", "1d": "1d",
}
OHLCV_COLS = ["ts", "open", "high", "low", "close", "volume", "quote_volume", "close_time"]
_ENABLED_STATUS = {"1", "ENABLED", "TRADING", "ONLINE", "ENABLE"}


def tf_ms(tf: str) -> int:
    if tf not in TIMEFRAME_MS:
        raise ValueError(f"Unsupported timeframe: {tf}")
    return TIMEFRAME_MS[tf]


def bar_close_ms(open_ms: int, tf: str) -> int:
    return int(open_ms) + tf_ms(tf) - 1


def mexc_interval(tf: str) -> str:
    if tf not in MEXC_INTERVAL:
        raise ValueError(f"Unsupported timeframe: {tf}")
    return MEXC_INTERVAL[tf]


class MEXCError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True)
class SymbolInfo:
    symbol: str
    raw_symbol: str
    base: str
    quote: str
    enabled: bool
    spot_allowed: bool
    tick_size: float
    step_size: float
    min_notional: float


class _RateLimiter:
    """Thread-safe token bucket."""

    def __init__(self, rps: float):
        self._rps = max(0.1, float(rps))
        self._capacity = max(1.0, self._rps)
        self._tokens = self._capacity
        self._last = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._rps)
                self._last = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rps
            time.sleep(max(0.0, wait))


class _CircuitBreaker:
    def __init__(self, threshold: int = 12, cooldown_s: float = 90.0):
        self.threshold = max(1, threshold)
        self.cooldown = cooldown_s
        self.failures = 0
        self.opened_at = 0.0
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            if self.failures < self.threshold:
                return True
            return (time.monotonic() - self.opened_at) >= self.cooldown

    def record(self, ok: bool) -> None:
        with self.lock:
            if ok:
                self.failures = 0
            else:
                self.failures += 1
                if self.failures == self.threshold:
                    self.opened_at = time.monotonic()


def _f(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


class MEXCClient:
    """Public MEXC Spot API client with bounded retries and rate limits."""

    def __init__(self, cfg: Config, *, session: requests.Session | None = None,
                 sync_time: bool | None = None):
        self.cfg = cfg
        self.base_url = cfg.text("exchange.base_url").rstrip("/")
        self.timeout = cfg.num("exchange.timeout_s")
        self.max_retries = max(0, cfg.integer("exchange.max_retries"))
        self.backoff = max(0.05, cfg.num("exchange.backoff_s"))
        self._limiter = _RateLimiter(cfg.num("exchange.rate_limit_rps"))
        self._breaker = _CircuitBreaker(
            cfg.integer("exchange.circuit_breaker_failures"),
            cfg.num("exchange.circuit_cooldown_s"),
        )
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": "Technomas-Quant-Scanner/3.0", "Accept": "application/json"})
        self._time_offset_ms = 0
        self._time_lock = threading.Lock()
        should_sync = cfg.boolean("exchange.server_time_sync") if sync_time is None else sync_time
        if should_sync:
            self.sync_server_time()

    @property
    def now_ms(self) -> int:
        with self._time_lock:
            return int(time.time() * 1000.0) + self._time_offset_ms

    def sync_server_time(self) -> int:
        try:
            t0 = time.time() * 1000.0
            payload = self._request("/api/v3/time", None, _sync=True)
            t1 = time.time() * 1000.0
            server = _f(payload.get("serverTime") if isinstance(payload, dict) else None)
            if server is not None:
                with self._time_lock:
                    self._time_offset_ms = int(server - (t0 + t1) / 2.0)
        except Exception as exc:  # keep local clock but do not hide the condition
            log.warning("server time sync failed (%s); using local clock", type(exc).__name__)
        return self._time_offset_ms

    def _sleep_s(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            ra = _f(retry_after)
            if ra is not None and ra >= 0:
                return min(60.0, ra)
        return self.backoff * (2 ** attempt) * (1.0 + random.random() * 0.3)

    def _request(self, path: str, params: dict | None, *, _sync: bool = False) -> Any:
        if not _sync and not self._breaker.allow():
            raise MEXCError(f"{path}: circuit breaker open", retryable=False)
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
            except requests.RequestException as exc:
                raise MEXCError(f"{path}: request error ({type(exc).__name__})", retryable=False) from exc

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
                if isinstance(payload, dict):
                    code = payload.get("code")
                    if code not in (None, 0, "0", 200, "200"):
                        self._breaker.record(False)
                        raise MEXCError(f"{path}: API code={code} msg={payload.get('msg')}", status=status)
                self._breaker.record(True)
                return payload

            self._breaker.record(False)
            retryable = status == 429 or 500 <= status < 600
            last = MEXCError(f"{path}: HTTP {status}", status=status, retryable=retryable)
            if status == 418:
                raise MEXCError(f"{path}: HTTP 418 (IP banned by MEXC)", status=status, retryable=False)
            if not retryable or attempt >= self.max_retries:
                raise last
            time.sleep(self._sleep_s(attempt, resp.headers.get("Retry-After")))
        raise MEXCError(f"{path}: request failed ({type(last).__name__})", retryable=True) from last

    # ---------------- metadata and tickers ----------------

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
            spot = bool(row.get("isSpotTradingAllowed", True))
            perms = row.get("permissions")
            if isinstance(perms, list) and perms and "SPOT" not in perms:
                spot = False
            tick = step = min_notional = 0.0
            for flt in row.get("filters", []) or []:
                if not isinstance(flt, dict):
                    continue
                ft = str(flt.get("filterType", "")).upper()
                if ft == "PRICE_FILTER":
                    tick = _f(flt.get("tickSize")) or tick
                elif ft == "LOT_SIZE":
                    step = _f(flt.get("stepSize")) or step
                elif ft in ("MIN_NOTIONAL", "NOTIONAL"):
                    min_notional = _f(flt.get("minNotional")) or min_notional
            out[f"{base}/{quote}"] = SymbolInfo(
                symbol=f"{base}/{quote}", raw_symbol=raw, base=base, quote=quote,
                enabled=enabled, spot_allowed=spot, tick_size=tick or 0.0,
                step_size=step or 0.0, min_notional=min_notional or 0.0,
            )
        if not out:
            raise MEXCError("exchangeInfo returned no symbols", retryable=False)
        return out

    def tickers(self) -> dict[str, dict[str, Any]]:
        """Return USDT tickers keyed by canonical symbol (e.g. BTC/USDT)."""
        rows = self._request("/api/v3/ticker/24hr", None)
        if not isinstance(rows, list):
            raise MEXCError("unexpected ticker payload (expected list)", retryable=False)
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw = str(row.get("symbol", "")).upper()
            if not raw.endswith("USDT") or len(raw) <= 4:
                continue
            base = raw[:-4]
            last, opn = _f(row.get("lastPrice")), _f(row.get("openPrice"))
            bid, ask = _f(row.get("bidPrice")), _f(row.get("askPrice"))
            qv = _f(row.get("quoteVolume"))
            change = ((last / opn) - 1.0) * 100.0 if (last and opn and opn > 0) else _f(row.get("priceChangePercent"))
            spread = None
            if bid and ask and bid > 0 and ask >= bid:
                spread = (ask - bid) / ((ask + bid) / 2.0) * 100.0
            out[f"{base}/USDT"] = {
                "raw_symbol": raw, "base": base, "quote": "USDT", "last": last,
                "open": opn, "bid": bid, "ask": ask, "quote_volume_24h": qv,
                "change_pct_24h": change, "ticker_spread_pct": spread,
            }
        return out

    # ---------------- candles ----------------

    def klines(self, symbol: str, tf: str, limit: int | None = None, *,
               start_ms: int | None = None, end_ms: int | None = None) -> pd.DataFrame:
        """Closed, validated OHLCV bars. Gaps are not filled; dropped rows are counted."""
        raw_symbol = symbol.replace("/", "").upper()
        step = tf_ms(tf)
        n = int(limit or self.cfg.integer("exchange.kline_limit"))
        n = max(1, min(1000, n))
        params: dict[str, Any] = {"symbol": raw_symbol, "interval": mexc_interval(tf), "limit": n}
        if start_ms is not None:
            params["startTime"] = int(start_ms)
        if end_ms is not None:
            params["endTime"] = int(end_ms)
        rows = self._request("/api/v3/klines", params)
        empty = pd.DataFrame(columns=OHLCV_COLS)
        empty.attrs.update(raw_rows=0, dropped_rows=0, unclosed_rows=0)
        if not isinstance(rows, list) or not rows:
            return empty

        now = self.now_ms
        recs: list[list[float]] = []
        dropped = unclosed = 0
        for row in rows:
            if not isinstance(row, list) or len(row) < 7:
                dropped += 1
                continue
            try:
                o_ms = int(row[0])
            except (TypeError, ValueError):
                dropped += 1
                continue
            if o_ms % step != 0:
                dropped += 1
                continue
            # A candle is closed only when the full interval has elapsed on server time.
            if o_ms + step > now:
                unclosed += 1
                continue
            c_ms = o_ms + step - 1
            vals = [_f(row[i]) for i in range(1, 6)]
            if any(v is None for v in vals):
                dropped += 1
                continue
            o, h, l, c, v = vals  # type: ignore[misc]
            if min(o, h, l, c) <= 0 or v < 0 or h < l or h < max(o, c) or l > min(o, c):
                dropped += 1
                continue
            qv = _f(row[7]) if len(row) > 7 else None
            if qv is None or qv < 0:
                qv = v * (h + l + c) / 3.0
            recs.append([float(o_ms), o, h, l, c, v, qv, float(c_ms)])
        df = pd.DataFrame(recs, columns=OHLCV_COLS)
        if not df.empty:
            df = df.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
            df["ts"] = df["ts"].astype("int64")
            df["close_time"] = df["close_time"].astype("int64")
        if start_ms is not None:
            df = df[df["ts"] >= int(start_ms)]
        if end_ms is not None:
            df = df[df["ts"] <= int(end_ms)]
        df = df.reset_index(drop=True)
        df.attrs.update(raw_rows=len(rows), dropped_rows=dropped, unclosed_rows=unclosed)
        return df

    def history(self, symbol: str, tf: str, start_ms: int, end_ms: int, *,
                max_pages: int = 80) -> pd.DataFrame:
        """Paginate klines from start_ms to end_ms inclusive. Only closed bars are returned."""
        step = tf_ms(tf)
        start = int(start_ms)
        end = int(end_ms)
        frames: list[pd.DataFrame] = []
        dropped = unclosed = 0
        pages = 0
        while start <= end and pages < max_pages:
            page = self.klines(symbol, tf, start_ms=start, end_ms=end)
            pages += 1
            dropped += int(page.attrs.get("dropped_rows", 0))
            unclosed += int(page.attrs.get("unclosed_rows", 0))
            if page.empty:
                break
            # Exclude any rows beyond the requested end.
            page = page[page["ts"] <= end]
            if page.empty:
                break
            frames.append(page)
            last_ts = int(page["ts"].iloc[-1])
            if last_ts + step > end:
                break
            start = last_ts + step
        if not frames:
            empty = pd.DataFrame(columns=OHLCV_COLS)
            empty.attrs.update(raw_rows=0, dropped_rows=dropped, unclosed_rows=unclosed, pages=pages)
            return empty
        df = pd.concat(frames, ignore_index=True).drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)
        df.attrs.update(raw_rows=len(df), dropped_rows=dropped, unclosed_rows=unclosed, pages=pages)
        return df

    def depth(self, symbol: str, limit: int | None = None) -> dict[str, Any]:
        n = int(limit or self.cfg.integer("exchange.depth_limit"))
        payload = self._request("/api/v3/depth", {
            "symbol": symbol.replace("/", "").upper(), "limit": max(5, min(1000, n)),
        })
        if not isinstance(payload, dict):
            raise MEXCError("unexpected depth payload", retryable=False)
        payload["_fetched_ms"] = self.now_ms
        return payload

    def agg_trades(self, symbol: str, limit: int | None = None) -> pd.DataFrame:
        """Optional taker-flow snapshot. Returns an empty frame when unavailable."""
        n = int(limit or self.cfg.integer("exchange.aggtrades_limit"))
        empty = pd.DataFrame(columns=["ts", "price", "qty", "notional", "buyer_maker"])
        try:
            rows = self._request("/api/v3/aggTrades", {
                "symbol": symbol.replace("/", "").upper(), "limit": max(50, min(1000, n)),
            })
        except MEXCError as exc:
            log.info("%s: aggTrades unavailable (%s)", symbol, exc)
            return empty
        if not isinstance(rows, list) or not rows:
            return empty
        recs = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            price, qty, ts = _f(row.get("p")), _f(row.get("q")), _f(row.get("T"))
            if price is None or qty is None or ts is None or price <= 0 or qty <= 0:
                continue
            recs.append([int(ts), price, qty, price * qty, bool(row.get("m", False))])
        df = pd.DataFrame(recs, columns=["ts", "price", "qty", "notional", "buyer_maker"])
        return df.sort_values("ts").reset_index(drop=True) if not df.empty else empty
