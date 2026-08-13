"""
Crypto Signal Bot - Configuration Module
آخر تحديث: المرحلة الرابعة
"""

from .settings import (
    # Enums
    MarketRegime,
    SignalDecision,
    BotMode,
    Environment,
    
    # Settings Classes
    ScoringWeights,
    SignalThresholds,
    MarketRegimeThresholds,
    TradingConfig,
    APIConfig,
    CacheTTLConfig,
    MTFConfig,
    LoggingConfig,
    TelegramConfig,
    BacktestConfig,
    CoinFilterConfig,
    
    # Default Instances
    DEFAULT_WEIGHTS,
    DEFAULT_THRESHOLDS,
    DEFAULT_REGIME,
    DEFAULT_TRADING,
    DEFAULT_API,
    DEFAULT_CACHE_TTL,
    DEFAULT_MTF,
    DEFAULT_LOGGING,
    DEFAULT_TELEGRAM,
    DEFAULT_BACKTEST,
    DEFAULT_COIN_FILTER,
    
    # Helper Functions
    create_default_configs,
    get_mandatory_conditions,
    get_mexc_interval_map,
    get_available_mexc_intervals,
)

__all__ = [
    # Enums
    "MarketRegime",
    "SignalDecision",
    "BotMode",
    "Environment",
    
    # Settings Classes
    "ScoringWeights",
    "SignalThresholds",
    "MarketRegimeThresholds",
    "TradingConfig",
    "APIConfig",
    "CacheTTLConfig",
    "MTFConfig",
    "LoggingConfig",
    "TelegramConfig",
    "BacktestConfig",
    "CoinFilterConfig",
    
    # Default Instances
    "DEFAULT_WEIGHTS",
    "DEFAULT_THRESHOLDS",
    "DEFAULT_REGIME",
    "DEFAULT_TRADING",
    "DEFAULT_API",
    "DEFAULT_CACHE_TTL",
    "DEFAULT_MTF",
    "DEFAULT_LOGGING",
    "DEFAULT_TELEGRAM",
    "DEFAULT_BACKTEST",
    "DEFAULT_COIN_FILTER",
    
    # Helper Functions
    "create_default_configs",
    "get_mandatory_conditions",
    "get_mexc_interval_map",
    "get_available_mexc_intervals",
]
