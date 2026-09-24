from pydantic import BaseModel, Field
from datetime import datetime
from typing import List, Optional, Literal
from enum import Enum

# ... (Keep previous Candle, SymbolInfo, Ticker models here) ...

class SwingType(str, Enum):
    HIGH = "HIGH"
    LOW = "LOW"

class SwingPoint(BaseModel):
    type: SwingType
    price: float
    index: int
    timestamp: datetime
    is_confirmed: bool = True

class StructureEventType(str, Enum):
    HH = "HH"
    HL = "HL"
    LH = "LH"
    LL = "LL"
    BOS = "BOS"  # Break of Structure (Continuation)
    CHoCH = "CHoCH" # Change of Character (Reversal)

class StructureEvent(BaseModel):
    type: StructureEventType
    price: float
    index: int
    timestamp: datetime
    broken_swing_index: Optional[int] = None

class MarketTrend(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    RANGING = "RANGING"
    UNKNOWN = "UNKNOWN"

class MarketStructureResult(BaseModel):
    trend: MarketTrend
    swing_highs: List[SwingPoint]
    swing_lows: List[SwingPoint]
    events: List[StructureEvent]
    last_hh: Optional[SwingPoint] = None
    last_hl: Optional[SwingPoint] = None
    last_lh: Optional[SwingPoint] = None
    last_ll: Optional[SwingPoint] = None

class BottomAnalysis(BaseModel):
    score: float = Field(ge=0.0, le=100.0)
    confidence_level: Literal["WEAK", "MODERATE", "STRONG", "NONE"]
    reasons: List[str]
    selling_exhaustion: bool = False
    liquidity_sweep: bool = False
    higher_low: bool = False
    momentum_shift: bool = False
    structure_shift: bool = False
    reclaim: bool = False
