from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Literal
from enum import Enum
from datetime import datetime

# ... (Keep all previous models: Candle, SwingPoint, MarketStructureResult, BottomAnalysis, etc.) ...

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
    
    # Analysis outputs
    bottom_confidence: str = "NONE"
    reasons: List[str] = []
    risks: List[str] = []
    
    # Metadata
    timestamp: datetime = Field(default_factory=datetime.utcnow)
