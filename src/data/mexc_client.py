"""MEXC Exchange Client using CCXT for Spot market data.
Ensures unified fetch_closed_ohlcv with strict sorting, duplicate rejection, and forming candle exclusion.
"""

from __future__ import annotations
import time
from typing import List, Dict, Any, Optional
import ccxt
import pandas as pd
from src.config import config
from src.data.data_validator import DataValidator
from src.data.universe import UniverseSelector
from src.data.cache import cache
from src.logger import logger


class MexcClient:
    """Robust client for fetching public MEXC SPOT market data via CCXT."""

    def __init__(self, exchange: Optional[ccxt.mexc] = None):
        if exchange is not None:
            self.exchange = exchange
        else:
            self.exchange = ccxt.mexc({
                "enableRateLimit": True,
                "timeout": config.scanner.request_timeout,
                "options": {
                    "defaultType": "spot",  # SPOT ONLY!
                },
            })

    def get_top_spot_usdt_symbols(
        self, limit: Optional[int] = None, use_cache: bool = True
    ) -> List[Dict[str, Any]]:
        """Delegates to UniverseSelector for clean architectural separation."""
        return UniverseSelector.get_spot_usdt_universe(
            exchange=self.exchange,
            limit=limit,
            use_cache=use_cache,
        )

    def fetch_closed_ohlcv(
        self,
        symbol: str,
        timeframe: str = "15m",
        limit: int = 500,
        max_retries: int = 3,
        use_cache: bool = True,
        allow_gaps: bool = False,
    ) -> Optional[pd.DataFrame]:
        """Unified method for fetching verified CLOSED candles only.

        Flow:
        MEXC API -> fetch OHLCV -> sort timestamp -> detect duplicates (reject if invalid)
        -> detect & drop forming unclosed candle -> validate OHLC integrity
        -> return CLOSED candles only.
        """
        # Extra 2 candles fetched from exchange to account for the dropped forming candle
        fetch_limit = limit + 2
        cache_key = f"closed_ohlcv_{symbol}_{timeframe}_{limit}"
        if use_cache:
            cached = cache.get(cache_key)
            if cached is not None:
                return cached

        retries = 0
        backoff = 1.0

        while retries < max_retries:
            try:
                raw_candles = self.exchange.fetch_ohlcv(
                    symbol=symbol,
                    timeframe=timeframe,
                    limit=fetch_limit,
                )

                if not raw_candles or len(raw_candles) == 0:
                    logger.warning(f"No OHLCV returned for {symbol} on {timeframe}")
                    return None

                df = pd.DataFrame(
                    raw_candles,
                    columns=["timestamp", "open", "high", "low", "close", "volume"]
                )

                # Validate and clean: strict drop of forming candle and duplicate rejection
                is_valid, clean_df, error_msg = DataValidator.validate_and_clean_ohlcv(
                    df=df,
                    timeframe=timeframe,
                    min_candles=min(limit, 50),
                    drop_forming_candle=True,
                    allow_gaps=allow_gaps,
                )

                if not is_valid or clean_df is None:
                    logger.warning(f"Data validation failed for {symbol} ({timeframe}): {error_msg}")
                    return None

                # Slice to requested limit of closed candles
                final_df = clean_df.iloc[-limit:].reset_index(drop=True)

                # Store in cache
                cache.set(cache_key, final_df, ttl=config.scanner.cache_ttl_seconds)
                return final_df

            except (ccxt.NetworkError, ccxt.RateLimitExceeded, ccxt.RequestTimeout) as e:
                retries += 1
                logger.warning(f"Transient error fetching {symbol} ({timeframe}) [attempt {retries}/{max_retries}]: {e}")
                time.sleep(backoff)
                backoff *= 2.0
            except ccxt.BadSymbol as e:
                logger.error(f"Bad or delisted symbol {symbol}: {e}")
                return None
            except Exception as e:
                logger.error(f"Unexpected error fetching OHLCV for {symbol}: {e}")
                return None

        return None

    def fetch_ohlcv_dataframe(
        self,
        symbol: str,
        timeframe: str = "15m",
        limit: int = 500,
        max_retries: int = 3,
        use_cache: bool = True,
    ) -> Optional[pd.DataFrame]:
        """Backward compatibility wrapper pointing to fetch_closed_ohlcv."""
        return self.fetch_closed_ohlcv(
            symbol=symbol,
            timeframe=timeframe,
            limit=limit,
            max_retries=max_retries,
            use_cache=use_cache,
            allow_gaps=True,
        )
