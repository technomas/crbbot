"""Universe qualification for liquid MEXC Spot USDT pairs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from scanner.config import Config
from scanner.exchange import SymbolInfo

LEVERAGED_RE = re.compile(r"^.+?[345][LS]$")


@dataclass
class UniverseCandidate:
    symbol: str
    base: str
    price: float
    quote_volume_24h: float
    change_pct_24h: float | None
    ticker_spread_pct: float | None
    bid: float | None
    ask: float | None


def _f(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def is_excluded_base(base: str, cfg: Config) -> bool:
    base_u = base.upper()
    excluded = {str(x).upper() for x in cfg.get("universe.exclude_bases", [])}
    if base_u in excluded:
        return True
    if cfg.boolean("universe.exclude_leveraged") and LEVERAGED_RE.match(base_u):
        return True
    return False


def evaluate_ticker(symbol: str, ticker: dict[str, Any], cfg: Config,
                    info: dict[str, SymbolInfo] | None = None) -> tuple[UniverseCandidate | None, str | None]:
    if "/" not in symbol:
        return None, "invalid symbol"
    base, quote = symbol.split("/", 1)
    if quote.upper() != cfg.text("universe.quote_asset").upper():
        return None, "quote asset"
    if info is not None:
        meta = info.get(symbol)
        if meta is None or not meta.enabled or not meta.spot_allowed:
            return None, "not enabled for spot trading"
    if is_excluded_base(base, cfg):
        return None, "excluded base/leveraged token"
    price = _f(ticker.get("last"))
    bid, ask = _f(ticker.get("bid")), _f(ticker.get("ask"))
    qv = _f(ticker.get("quote_volume_24h"))
    if price is None or qv is None or price <= 0 or qv < 0:
        return None, "invalid ticker values"
    if price < cfg.num("universe.min_price"):
        return None, "price below minimum"
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return None, "missing/crossed bid-ask"
    mid = (bid + ask) / 2.0
    spread = (ask - bid) / mid * 100.0 if mid > 0 else 999.0
    if qv < cfg.num("universe.min_quote_volume_24h"):
        return None, "24h quote volume below minimum"
    if spread > cfg.num("universe.max_spread_pct"):
        return None, "ticker spread above maximum"
    return UniverseCandidate(
        symbol=symbol, base=base, price=price, quote_volume_24h=qv,
        change_pct_24h=_f(ticker.get("change_pct_24h")), ticker_spread_pct=spread, bid=bid, ask=ask,
    ), None


def build_universe(tickers: dict[str, dict[str, Any]], cfg: Config,
                   info: dict[str, SymbolInfo] | None = None, *, max_symbols: int | None = None) -> tuple[list[UniverseCandidate], dict[str, int]]:
    candidates: list[UniverseCandidate] = []
    rejected: dict[str, int] = {}
    for symbol, ticker in tickers.items():
        candidate, reason = evaluate_ticker(symbol, ticker, cfg, info)
        if candidate is not None:
            candidates.append(candidate)
        else:
            rejected[reason or "unknown"] = rejected.get(reason or "unknown", 0) + 1
    candidates.sort(key=lambda c: c.quote_volume_24h, reverse=True)
    limit = int(cfg.integer("universe.top_n") if max_symbols is None or max_symbols <= 0 else max_symbols)
    return candidates[:limit], rejected
