"""Shared enums and data structures."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class MarketRegime(str, Enum):
    STRONG_BULL = "STRONG_BULL"
    BULL = "BULL"
    SIDEWAYS = "SIDEWAYS"
    BEAR = "BEAR"
    STRONG_BEAR = "STRONG_BEAR"
    UNKNOWN = "UNKNOWN"


class SetupStage(str, Enum):
    EARLY_ACCUMULATION = "EARLY_ACCUMULATION"
    EARLY_REVERSAL = "EARLY_REVERSAL"
    PRE_BREAKOUT = "PRE_BREAKOUT"
    CONFIRMED_BREAKOUT = "CONFIRMED_BREAKOUT"
    LATE_EXTENSION = "LATE_EXTENSION"
    PUMP_RISK = "PUMP_RISK"
    NO_SETUP = "NO_SETUP"


class Grade(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    WATCHLIST = "WATCHLIST"
    NO_TRADE = "NO_TRADE"


class Action(str, Enum):
    BUY = "BUY"
    WATCHLIST = "WATCHLIST"
    NO_TRADE = "NO_TRADE"


@dataclass
class TradePlan:
    entry: float
    invalidation: float
    targets: dict[str, float]
    stop_distance: float
    risk_per_unit: float
    rr_gross_tp1: float
    rr_net_tp1: float
    rr_net_tp2: float
    entry_basis: float = 0.0
    notes: list[str] = field(default_factory=list)


@dataclass
class ScoreBreakdown:
    factors: dict[str, float] = field(default_factory=dict)
    weights_used: dict[str, float] = field(default_factory=dict)
    raw: float = 0.0
    penalties: float = 0.0
    final: float = 0.0
    evidence_families: int = 0
    factors_above_50: int = 0
    caps_applied: list[str] = field(default_factory=list)


@dataclass
class SignalDecision:
    symbol: str
    stage: SetupStage
    grade: Grade
    action: Action
    score: ScoreBreakdown
    plan: TradePlan | None
    regime: MarketRegime
    reasons: list[str] = field(default_factory=list)
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    hard_gate_failures: list[str] = field(default_factory=list)
    timeframe_alignment: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_buy(self) -> bool:
        return self.action == Action.BUY
