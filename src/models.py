from pydantic import BaseModel, Field
from datetime import datetime
from typing import List, Optional, Literal
from enum import Enum

# ==========================================
# 1. Data Layer Models
# ==========================================
class Candle(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades_count: int = 0

    @classmethod
    def from_mexc_list(cls, data: list) -> "Candle":
        return cls(
            timestamp=datetime.fromtimestamp(data[0] / 1000),
            open=float(data[1]),
            high=float(data[2]),
            low=float(data[3]),
            close=float(data[4]),
            volume=float(data[5]),
            quote_volume=float(data[7]),
            trades_count=int(data[8]) if len(data) > 8 else 0
        )

class SymbolInfo(BaseModel):
    symbol: str
    base_asset: str
    quote_asset: str
    status: str
    is_spot_trading_allowed: bool

class Ticker(BaseModel):
    symbol: str
    last_price: float
    volume: float
    quote_volume: float

# ==========================================
# 2. Analysis Layer Models
# ==========================================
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
    BOS = "BOS"
    CHoCH = "CHoCH"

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

# ==========================================
# 3. Strategy & Notification Layer Models
# ==========================================
class SignalLevel(str, Enum):
    NO_SIGNAL = "NO_SIGNAL"
    WATCH = "WATCH"
    EARLY_SETUP = "EARLY_SETUP"
    CONFIRMED_SETUP = "CONFIRMED_SETUP"

class TradeSetup(BaseModel):
    entry_zone_low: float
    entry_zone_high: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float
    risk_reward_ratio: float
    atr: float

class MTFContext(BaseModel):
    h4_trend: str
    h1_trend: str
    m15_trend: str
    is_htf_bearish: bool
    is_mtf_aligned_bullish: bool

class SignalResult(BaseModel):
    symbol: str
    level: SignalLevel
    score: float = Field(ge=0.0, le=100.0)
    setup_type: str = "Unknown"
    trade_setup: Optional[TradeSetup] = None
    
    bottom_confidence: str = "NONE"
    reasons: List[str] = []
    risks: List[str] = []
    
    timestamp: datetime = Field(default_factory=datetime.utcnow)
