"""Pre-Breakout / Fast Explosion Engine.
Detects early accumulation setups prior to breakout expansion:
- Downtrend Exhaustion
- Volatility Compression
- Selling Absorption
- Liquidity Sweep & Reclaim
- Bullish RSI Divergence
- Volume Ratio & Acceleration
- Early Market Structure Shift
"""

from __future__ import annotations
from typing import Optional
import pandas as pd
from src.config import config
from src.models import (
    PreBreakoutSetup,
    SignalStatus,
    ExhaustionMetrics,
    CompressionMetrics,
    AbsorptionMetrics,
    MarketStructure,
    LiquidityState,
    RSIDivergenceResult,
    VolumeAnalysis,
)
from src.strategy.exhaustion import detect_downtrend_exhaustion
from src.strategy.compression import detect_compression
from src.strategy.absorption import detect_selling_absorption
from src.strategy.liquidity import detect_liquidity_sweep
from src.indicators.divergence import detect_bullish_rsi_divergence
from src.indicators.volume import analyze_volume
from src.strategy.market_structure import analyze_market_structure


def evaluate_pre_breakout(
    df: pd.DataFrame,
    symbol: str = "UNKNOWN",
    eval_index: Optional[int] = None,
) -> PreBreakoutSetup:
    """Evaluates whether current closed candles constitute a PRE-BREAKOUT / FAST EXPLOSION CANDIDATE.

    Strict Distinction:
    Accumulation Evidence Score (0 - 100) measures technical structural alignment, NOT win probability.
    Status will be PRE_BREAKOUT_WATCH (NO BUY signal issued here).
    """
    n = len(df)
    idx = eval_index if eval_index is not None else n - 1

    cfg_pb = config.strategy.pre_breakout

    # 1. Exhaustion
    exhaustion = detect_downtrend_exhaustion(df, eval_index=idx)

    # 2. Compression
    compression = detect_compression(df, eval_index=idx)

    # 3. Selling Absorption
    absorption = detect_selling_absorption(df, eval_index=idx)

    # 4. Liquidity Sweep & Reclaim
    liquidity = detect_liquidity_sweep(df, eval_index=idx)

    # 5. RSI Bullish Divergence
    rsi_div = detect_bullish_rsi_divergence(df, eval_index=idx)

    # 6. Volume Dynamics & Acceleration
    vol = analyze_volume(df, eval_index=idx)

    # 7. Market Structure & Early Shift
    struct = analyze_market_structure(df, eval_index=idx)

    # Accumulation Evidence Scoring (0 to 100 max)
    # Exhaustion: Max 20
    # Compression: Max 15
    # Absorption: Max 15
    # Liquidity Sweep/Reclaim: Max 15
    # RSI Divergence: Max 15
    # Volume Dynamics: Max 10
    # Structure Shift: Max 10
    score_exh = exhaustion.score
    score_comp = min(15.0, compression.score * 0.75)
    score_abs = min(15.0, absorption.score * 0.75)
    score_liq = liquidity.liquidity_score
    score_rsi = rsi_div.divergence_score
    score_vol = min(10.0, vol.volume_score * 0.5)
    score_struct = 10.0 if (struct.has_bullish_choch or struct.early_structure_shift) else 4.0

    total_accum_score = round(
        score_exh + score_comp + score_abs + score_liq + score_rsi + score_vol + score_struct,
        1,
    )
    total_accum_score = min(100.0, total_accum_score)

    # Mandatory Gates for Pre-Breakout Candidate
    is_exhausted_pass = exhaustion.is_exhausted if cfg_pb.require_exhaustion else True
    is_compressed_pass = compression.is_compressed if cfg_pb.require_compression else True
    is_absorbed_pass = absorption.is_absorbed if cfg_pb.require_absorption else True
    is_liq_pass = liquidity.confirmed if cfg_pb.require_liquidity_sweep else True
    is_div_pass = rsi_div.valid if cfg_pb.require_divergence else True
    is_vol_accel_pass = vol.is_acceleration_confirmed if cfg_pb.require_volume_acceleration else True

    # Candidate qualifies as PRE-BREAKOUT WATCH when score meets threshold and core gates pass
    qualifies_watch = (
        total_accum_score >= cfg_pb.minimum_watch_score
        and (is_exhausted_pass or score_exh >= 10.0)
        and (is_compressed_pass or is_absorbed_pass)
        and (is_liq_pass or is_div_pass)
    )

    # Ready for confirmation breakout
    is_ready = qualifies_watch and (total_accum_score >= cfg_pb.minimum_confirm_score)

    return PreBreakoutSetup(
        symbol=symbol,
        status=SignalStatus.PRE_BREAKOUT_WATCH,
        exhaustion=exhaustion,
        compression=compression,
        absorption=absorption,
        liquidity_confirmed=liquidity.confirmed,
        divergence_confirmed=rsi_div.valid,
        volume_ratio=vol.volume_ratio,
        volume_acceleration=vol.volume_acceleration,
        structure_shift=struct.early_structure_shift,
        accumulation_evidence_score=total_accum_score,
        is_watch_candidate=qualifies_watch,
        is_ready_for_confirmation=is_ready,
    )
