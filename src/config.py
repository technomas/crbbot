"""Centralized configuration module for the MEXC SPOT Signal Scanner.
The single authoritative source of truth for both Confirmed Breakout and Pre-Breakout / Explosion strategies.
"""

from __future__ import annotations
import os
from typing import List
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# Load local .env if present
load_dotenv()


class TimeframesConfig(BaseModel):
    macro: str = Field(default="4h", description="Macro trend & structure timeframe (determines direction)")
    confirmation: str = Field(default="1h", description="Intermediate alignment & setup confirmation")
    entry: str = Field(default="15m", description="Execution & breakout timeframe")


class BacktestConfig(BaseModel):
    evaluation_candles: int = Field(default=500, description="Minimum historical closed candles for evaluation")
    warmup_candles: int = Field(default=100, description="Warmup candles for indicator stability")
    min_win_rate: float = Field(default=0.60, description="Strict minimum win rate (0.60 = 60%)")
    min_trades: int = Field(default=20, description="Strict minimum backtest sample size of trades")
    min_profit_factor: float = Field(default=1.20, description="Minimum profit factor (Gross Profit / Gross Loss)")
    min_expectancy_r: float = Field(default=0.10, description="Minimum mathematical expectancy in R multiples")
    max_drawdown: float = Field(default=0.25, description="Maximum allowable historical drawdown (25%)")
    commission_rate: float = Field(default=0.001, description="SPOT commission per side (0.1% for MEXC taker/maker)")
    slippage_pct: float = Field(default=0.0005, description="Simulated slippage (0.05%)")
    train_split_ratio: float = Field(default=0.70, description="Walk-forward In-Sample split ratio")


class RiskConfig(BaseModel):
    capital: float = Field(default=1000.0, description="Total capital in USDT")
    risk_percent: float = Field(default=1.0, description="Risk percentage per setup (e.g. 1.0%)")
    max_position_percent: float = Field(default=25.0, description="Maximum position cap as % of capital (25%)")
    min_position_usdt: float = Field(default=5.0, description="Minimum position size in USDT for MEXC Spot")
    min_stop_distance_pct: float = Field(default=0.005, description="Minimum stop distance percent (0.5%)")
    max_stop_distance_pct: float = Field(default=0.10, description="Maximum stop distance percent (10%)")
    min_stop_distance_atr_mult: float = Field(default=0.5, description="Minimum stop distance in ATR multiples")
    min_rr: float = Field(default=1.5, description="Minimum Risk to Reward Ratio required (TP1)")


class VolumeConfig(BaseModel):
    ratio_window: int = Field(default=20, description="Rolling window for baseline volume (shifted by 1)")
    acceleration_short_window: int = Field(default=10, description="Short-term rolling median volume window")
    acceleration_long_window: int = Field(default=50, description="Long-term rolling median volume window")
    min_volume_ratio: float = Field(default=1.0, description="Minimum ratio for base volume adequacy")
    breakout_volume_ratio: float = Field(default=1.5, description="Volume ratio required on confirmation breakout")
    min_volume_acceleration: float = Field(default=1.10, description="Minimum volume acceleration (short/long median)")


class ExhaustionConfig(BaseModel):
    lookback_bars: int = Field(default=40, description="Lookback window to assess prior downtrend and exhaustion")
    min_decline_atr_mult: float = Field(default=3.0, description="Minimum cumulative decline in ATR multiples")
    momentum_deterioration_threshold: float = Field(default=0.70, description="Ratio of recent downside move vs earlier")
    range_contraction_threshold: float = Field(default=0.75, description="Ratio of recent candle ranges vs trend average")


class CompressionConfig(BaseModel):
    short_window: int = Field(default=10, description="Short-term window for candle range volatility")
    long_window: int = Field(default=30, description="Long-term window for candle range volatility")
    max_compression_ratio: float = Field(default=0.70, description="Short range median / Long range median threshold")


class AbsorptionConfig(BaseModel):
    window: int = Field(default=15, description="Lookback window to evaluate selling absorption")
    volume_surge_ratio: float = Field(default=1.20, description="Volume elevation relative to baseline")
    max_price_drop_pct: float = Field(default=1.5, description="Maximum allowed downward price progress despite high volume")
    wick_rejection_min_pct: float = Field(default=0.30, description="Lower wick percentage indicating buy absorption")


class PreBreakoutConfig(BaseModel):
    enabled: bool = Field(default=True, description="Enable Pre-Breakout / Fast Explosion detection pipeline")
    minimum_watch_score: float = Field(default=60.0, description="Minimum score to flag as PRE-BREAKOUT WATCH")
    minimum_confirm_score: float = Field(default=75.0, description="Minimum score required after confirmation breakout")
    require_exhaustion: bool = Field(default=True, description="Require downtrend exhaustion evidence")
    require_compression: bool = Field(default=True, description="Require range compression evidence")
    require_absorption: bool = Field(default=True, description="Require selling absorption evidence")
    require_liquidity_sweep: bool = Field(default=True, description="Require liquidity sweep & reclaim")
    require_divergence: bool = Field(default=True, description="Require bullish RSI divergence")
    require_volume_acceleration: bool = Field(default=True, description="Require short/long volume acceleration")


class LiquidityConfig(BaseModel):
    min_24h_quote_volume: float = Field(default=300000.0, description="Minimum 24h quote volume to ensure tradeability")
    max_spread_pct: float = Field(default=0.60, description="Maximum allowed bid/ask spread percent (0.60%)")


class StrategyConfig(BaseModel):
    # Mandatory Gates enforcement
    require_4h_bullish: bool = Field(default=True, description="Strict rule: 15M cannot oppose 4H macro trend")
    allow_early_reversal: bool = Field(default=False, description="Whether to allow early pre-breakout if 4H is in transition")
    require_1h_alignment: bool = Field(default=True, description="1H must confirm bullish/neutral structure")
    require_order_block: bool = Field(default=True, description="Must have validated OB connected to Structure Break")
    require_liquidity_sweep: bool = Field(default=True, description="Long setup requires liquidity sweep and reclaim")
    require_rsi_divergence: bool = Field(default=True, description="Mandatory bullish RSI divergence gate")
    require_volume_confirmation: bool = Field(default=True, description="Mandatory breakout volume confirmation")

    # Sub-component configurations
    volume: VolumeConfig = Field(default_factory=VolumeConfig)
    exhaustion: ExhaustionConfig = Field(default_factory=ExhaustionConfig)
    compression: CompressionConfig = Field(default_factory=CompressionConfig)
    absorption: AbsorptionConfig = Field(default_factory=AbsorptionConfig)
    pre_breakout: PreBreakoutConfig = Field(default_factory=PreBreakoutConfig)
    liquidity: LiquidityConfig = Field(default_factory=LiquidityConfig)

    # Order Block
    ob_displacement_atr_mult: float = Field(default=1.3, description="Minimum displacement size in ATR multiples")
    ob_volume_ratio_threshold: float = Field(default=1.5, description="Volume ratio of displacement vs median")
    ob_max_age_candles: int = Field(default=50, description="Maximum candles an OB remains fresh")

    # Pivots & Anti-Lookahead Lag
    pivot_left: int = Field(default=5, description="Left bars required for swing pivot")
    pivot_right: int = Field(default=3, description="Right bars required for pivot confirmation (lag window)")

    # RSI & Divergence
    rsi_period: int = Field(default=14, description="RSI calculation period")
    rsi_oversold: float = Field(default=40.0, description="RSI boundary for bullish divergence anchor")
    min_pivot_distance: int = Field(default=5, description="Minimum bars between divergence pivots")
    max_pivot_distance: int = Field(default=60, description="Maximum bars between divergence pivots")
    min_rsi_difference: float = Field(default=1.5, description="Minimum positive slope in RSI lows")

    # Buffers
    confirmation_buffer_atr: float = Field(default=0.1, description="ATR buffer above resistance for confirmation")
    invalidation_buffer_atr: float = Field(default=0.15, description="ATR buffer below OB / swing for invalidation")

    # Scoring
    min_signal_score: int = Field(default=70, description="Minimum composite quality score (0-100) to approve")


class TelegramConfig(BaseModel):
    bot_token: str = Field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "").strip())
    chat_id: str = Field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", "").strip())
    enabled: bool = Field(default=True, description="Enable telegram sending")
    send_watch_alerts: bool = Field(default=True, description="Send PRE-BREAKOUT WATCH alerts to telegram")
    send_rejected_reasons: bool = Field(default=False, description="Send debug log to telegram for rejected setups")


class ScannerConfig(BaseModel):
    exchange_id: str = "mexc"
    quote_currency: str = "USDT"
    min_24h_volume_usdt: float = Field(default=300000.0, description="Minimum 24h quote volume to scan")
    top_symbols_count: int = Field(
        default_factory=lambda: int(os.getenv("SCANNER_TOP_SYMBOLS", "60"))
    )
    dry_run: bool = Field(
        default_factory=lambda: os.getenv("DRY_RUN", "false").lower() in ("true", "1", "yes")
    )
    request_timeout: int = 15000  # ms
    rate_limit_delay_ms: int = 100
    cache_ttl_seconds: int = 300


class AppConfig(BaseModel):
    timeframes: TimeframesConfig = Field(default_factory=TimeframesConfig)
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)
    risk: RiskConfig = Field(default_factory=RiskConfig)
    strategy: StrategyConfig = Field(default_factory=StrategyConfig)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    scanner: ScannerConfig = Field(default_factory=ScannerConfig)


# Global default configuration instance
config = AppConfig()
