"""Data models and type definitions for the MEXC SPOT Signal Scanner.
Implements strict state machines, anti-lookahead confirmation tags, Pre-Breakout Watch types, and validation containers.
"""

from __future__ import annotations
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class TrendDirection(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    TRANSITION = "TRANSITION"


class OBStatus(str, Enum):
    UNMITIGATED = "UNMITIGATED"
    TESTED = "TESTED"
    BROKEN = "BROKEN"


class OBType(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"


class SignalStatus(str, Enum):
    APPROVED = "APPROVED"
    PRE_BREAKOUT_WATCH = "PRE_BREAKOUT_WATCH"
    WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    REJECTED = "REJECTED"
    INVALIDATED = "INVALIDATED"


class StrategyPath(str, Enum):
    CONFIRMED_BREAKOUT = "CONFIRMED_BREAKOUT"
    PRE_BREAKOUT = "PRE_BREAKOUT"


class OrderBlock(BaseModel):
    symbol: str
    timeframe: str
    index: int
    timestamp: int
    ob_type: OBType
    ob_high: float
    ob_low: float
    ob_mid: float
    displacement_score: float  # Normalized 0.0 - 1.0 based on displacement size
    volume_ratio: float
    structure_level: float  # Confirmed swing level broken by displacement
    ob_status: OBStatus = OBStatus.UNMITIGATED
    mitigated: bool = False
    invalidated: bool = False
    is_valid: bool = True

    @property
    def ob_strength(self) -> float:
        return self.displacement_score

    @property
    def ob_volume_ratio(self) -> float:
        return self.volume_ratio

    @property
    def displacement_atr_mult(self) -> float:
        return round(self.displacement_score * 2.0, 2)


class Pivot(BaseModel):
    index: int
    timestamp: int
    price: float
    pivot_type: str  # "HIGH" or "LOW"
    confirmed_at_index: int  # Exact bar index when pivot was confirmed (anti-lookahead)
    confirmed_at_timestamp: int  # Timestamp when confirmed


class MarketStructure(BaseModel):
    timeframe: str
    trend: TrendDirection
    last_swing_high: Optional[float] = None
    last_swing_low: Optional[float] = None
    last_bos_index: Optional[int] = None
    last_choch_index: Optional[int] = None
    has_bullish_bos: bool = False
    has_bullish_choch: bool = False
    early_structure_shift: bool = False  # Early CHoCH on candidate candle
    structure_quality: float = 0.0  # 0 to 15


class MarketContext(BaseModel):
    """Multi-Timeframe Macro Context (4H -> 1H -> 15M)."""
    macro_4h_trend: TrendDirection
    macro_4h_swing_low: Optional[float] = None
    conf_1h_trend: TrendDirection
    entry_15m_trend: TrendDirection
    macro_aligned: bool
    rejection_reason: Optional[str] = None


class LiquidityState(BaseModel):
    has_sweep: bool = False
    reclaimed: bool = False
    confirmed: bool = False  # Liquidity Gate: sweep previous low + close back above + rejection
    sweep_low: Optional[float] = None
    reclaim_price: Optional[float] = None
    wick_rejection_ratio: float = 0.0
    volume_expansion: bool = False
    liquidity_score: float = 0.0  # 0 to 15


class RSIDivergenceResult(BaseModel):
    has_divergence: bool = False
    valid: bool = False  # Mandatory Gate
    price_pivot_1: Optional[float] = None
    price_pivot_2: Optional[float] = None
    rsi_pivot_1: Optional[float] = None
    rsi_pivot_2: Optional[float] = None
    price_change_pct: float = 0.0
    rsi_change: float = 0.0
    confirmed_at_index: Optional[int] = None
    confirmation_time: Optional[int] = None
    divergence_score: float = 0.0  # 0 to 15


class VolumeAnalysis(BaseModel):
    current_volume: float
    baseline_volume: float  # shift(1).rolling(window).median()
    volume_ratio: float
    volume_acceleration: float = 1.0  # short median / long median
    is_volume_confirmed: bool = False
    is_acceleration_confirmed: bool = False
    volume_strength: float = 0.0
    volume_score: float = 0.0  # 0 to 20

    @property
    def median_volume(self) -> float:
        return self.baseline_volume


# -------------------------------------------------------------
# New Pre-Breakout / Explosion Components
# -------------------------------------------------------------
class ExhaustionMetrics(BaseModel):
    is_exhausted: bool = False
    decline_magnitude_atr: float = 0.0
    momentum_deterioration_ratio: float = 1.0
    range_contraction_ratio: float = 1.0
    support_reaction_count: int = 0
    score: float = 0.0  # 0 to 20
    details: str = ""


class CompressionMetrics(BaseModel):
    is_compressed: bool = False
    short_range_median: float = 0.0
    long_range_median: float = 0.0
    compression_ratio: float = 1.0  # short / long
    score: float = 0.0  # 0 to 20
    details: str = ""


class AbsorptionMetrics(BaseModel):
    is_absorbed: bool = False  # True when SELLING_ABSORPTION is confirmed
    volume_surge_ratio: float = 1.0
    price_progress_pct: float = 0.0
    wick_rejection_pct: float = 0.0
    score: float = 0.0  # 0 to 20
    details: str = ""


class PreBreakoutSetup(BaseModel):
    symbol: str
    status: SignalStatus = SignalStatus.PRE_BREAKOUT_WATCH
    exhaustion: ExhaustionMetrics
    compression: CompressionMetrics
    absorption: AbsorptionMetrics
    liquidity_confirmed: bool
    divergence_confirmed: bool
    volume_ratio: float
    volume_acceleration: float
    structure_shift: bool
    accumulation_evidence_score: float  # 0 to 100 (rating, NOT probability)
    is_watch_candidate: bool = False
    is_ready_for_confirmation: bool = False


class MarketLocationResult(BaseModel):
    drawdown_pct: float
    at_support: bool
    macro_rsi: float
    score: float = 0.0  # 100.0 or 0.0 (Hard gate)
    is_valid: bool = False
    reason: Optional[str] = None


class AccumulationScoreResult(BaseModel):
    range_stability_score: float = 0.0
    compression_score: float = 0.0
    sweep_reclaim_score: float = 0.0
    total_score: float = 0.0  # 0 to 100
    details: Optional[str] = None


class VolumeMomentumResult(BaseModel):
    whale_absorption_score: float = 0.0
    obv_divergence_score: float = 0.0
    volume_surge_score: float = 0.0
    total_score: float = 0.0  # 0 to 100
    details: Optional[str] = None


class TechnicalSetupResult(BaseModel):
    reversal_candle_score: float = 0.0
    micro_trend_break_score: float = 0.0
    momentum_cross_score: float = 0.0
    total_score: float = 0.0  # 0 to 100
    details: Optional[str] = None


class RocketScore(BaseModel):
    market_location_score: float = 0.0  # Hard Gate: 100% or Reject
    accumulation_score: float = 0.0     # 0 to 100%
    volume_score: float = 0.0           # 0 to 100%
    technical_score: float = 0.0        # 0 to 100%
    total_score: float = 0.0            # 0 to 100% (Composite)
    confidence_pct: float = 0.0
    timing_estimate: str = "قريب (4-12 ساعة)"
    detected_patterns: List[str] = Field(default_factory=list)
    is_qualified: bool = False


class TradeLevels(BaseModel):
    entry_reference: float
    entry_zone_low: float
    entry_zone_high: float
    confirmation_level: float
    invalidation_level: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float
    stop_distance_pct: float
    rr_tp1: float
    rr_tp2: float
    rr_tp3: float
    rr_blended: float = 1.0
    position_size_usdt: float
    risk_amount_usdt: float
    position_size_recommendation: str = "2-3% من رأس المال"
    is_valid: bool = True
    invalidation_message: Optional[str] = None

    @property
    def entry_price(self) -> float:
        return self.entry_reference

    @property
    def rr_ratio(self) -> float:
        return self.rr_tp2


class BacktestMetrics(BaseModel):
    candles_evaluated: int
    total_trades: int
    wins: int
    losses: int
    win_rate_pct: float
    loss_rate_pct: float
    profit_factor: float
    expectancy_r: float
    average_win_pct: float
    average_loss_pct: float
    max_drawdown_pct: float
    consecutive_losses: int
    consecutive_wins: int
    passed_gate: bool
    rejection_reason: Optional[str] = None
    is_in_sample_passed: bool = True
    is_out_of_sample_passed: bool = True


class SignalScoreBreakdown(BaseModel):
    order_block_score: float = Field(0.0, description="Max 20")
    structure_score: float = Field(0.0, description="Max 15")
    liquidity_score: float = Field(0.0, description="Max 15")
    volume_score: float = Field(0.0, description="Max 20")
    rsi_score: float = Field(0.0, description="Max 15")
    breakout_score: float = Field(0.0, description="Max 10")
    rr_score: float = Field(0.0, description="Max 5")
    total_score: float = Field(0.0, description="Max 100")


class MandatoryGatesCheck(BaseModel):
    valid_macro_4h: bool = False
    valid_confirmation_1h: bool = False
    valid_ob: bool = False
    valid_liquidity: bool = False
    valid_divergence: bool = False
    valid_volume: bool = False
    valid_confirmation_breakout: bool = False
    valid_invalidation: bool = False
    valid_rr: bool = False
    valid_risk: bool = False
    valid_backtest: bool = False
    valid_spread: bool = True
    all_passed: bool = False
    first_failure_reason: Optional[str] = None


class SignalReport(BaseModel):
    symbol: str
    status: SignalStatus
    strategy_path: StrategyPath = StrategyPath.CONFIRMED_BREAKOUT
    decision_reason: str
    current_price: float
    bid_ask_spread_pct: Optional[float] = None
    signal_hash: Optional[str] = None  # Setup identity for deduplication
    context: Optional[MarketContext] = None
    order_block: Optional[OrderBlock] = None
    market_structure: Optional[MarketStructure] = None
    liquidity: Optional[LiquidityState] = None
    rsi_divergence: Optional[RSIDivergenceResult] = None
    volume: Optional[VolumeAnalysis] = None
    pre_breakout: Optional[PreBreakoutSetup] = None
    rocket_score: Optional[RocketScore] = None
    levels: Optional[TradeLevels] = None
    gates: Optional[MandatoryGatesCheck] = None
    score: SignalScoreBreakdown = Field(default_factory=SignalScoreBreakdown)
    backtest: Optional[BacktestMetrics] = None
    timestamp: int = 0
