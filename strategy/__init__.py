"""
Crypto Signal Bot - Strategy Module
"""

from .scoring import (
    MarketData,
    SignalResult,
    ScoringEngine,
    create_default_engine,
    score_to_emoji,
    format_score_breakdown,
)

from .mtf import (
    # Enums
    TimeframeTrend,
    SetupQuality,
    TrendAlignment,
    
    # Data Classes
    Candle,
    TimeframeData,
    MTFAnalysisResult,
    
    # Managers & Engines
    TimeframeManager,
    TrendDetector,
    AlignmentEngine,
    SetupQualityDetector,
    ConflictResolver,
    MultiTimeframeAnalyzer,
    
    # Helper Functions
    create_default_analyzer,
    format_trends,
)

__all__ = [
    # From scoring
    "MarketData",
    "SignalResult",
    "ScoringEngine",
    "create_default_engine",
    "score_to_emoji",
    "format_score_breakdown",
    
    # From mtf
    "TimeframeTrend",
    "SetupQuality",
    "TrendAlignment",
    "Candle",
    "TimeframeData",
    "MTFAnalysisResult",
    "TimeframeManager",
    "TrendDetector",
    "AlignmentEngine",
    "SetupQualityDetector",
    "ConflictResolver",
    "MultiTimeframeAnalyzer",
    "create_default_analyzer",
    "format_trends",
]
