"""
Phase 6 — market data validation and normalization.

Rules:
- reject malformed OHLCV rows
- remove exact timestamp duplicates
- sort chronologically
- reject impossible OHLC relationships
- optionally require contiguous candles
- never silently fabricate missing candles
"""

from __future__ import annotations
from typing import Iterable, List, Tuple
from .models import Candle


class DataQualityError(ValueError):
    pass


def normalize_candles(rows: Iterable, timeframe_ms: int | None = None) -> List[Candle]:
    parsed = []
    for row in rows:
        if isinstance(row, Candle):
            c=row
        else:
            if len(row) < 6:
                raise DataQualityError("OHLCV row must contain 6 fields")
            try:
                c=Candle(
                    int(float(row[0])),
                    float(row[1]), float(row[2]), float(row[3]),
                    float(row[4]), float(row[5]),
                )
            except (TypeError, ValueError) as e:
                raise DataQualityError(f"Invalid OHLCV row: {row}") from e
        if not c.is_valid:
            raise DataQualityError(f"Invalid OHLCV values at {c.timestamp}")
        parsed.append(c)

    # Deduplicate by timestamp, keeping the last occurrence.
    dedup={c.timestamp:c for c in parsed}
    result=sorted(dedup.values(), key=lambda x:x.timestamp)

    if timeframe_ms and len(result) > 1:
        gaps=[]
        for a,b in zip(result,result[1:]):
            delta=b.timestamp-a.timestamp
            if delta != timeframe_ms:
                gaps.append((a.timestamp,b.timestamp,delta))
        if gaps:
            raise DataQualityError(
                f"Non-contiguous candle series: {len(gaps)} gap(s); first={gaps[0]}"
            )
    return result
