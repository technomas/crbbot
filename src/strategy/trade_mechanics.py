"""
Advanced Trade Mechanics & Risk Execution Engine.
Calculates exact Stop Loss, Multi-Tier Take Profits (1:2, 1:3.5, 1:5.5),
Multi-Step Stepped Trailing Stop, and exact Capital Position Sizing.
"""

from dataclasses import dataclass
from typing import Optional
from pydantic import BaseModel


class TrailingStopLevels(BaseModel):
    activation_price: float
    trail_distance_pct: float
    step_1_price: float  # عند ربح +2%
    step_2_price: float  # عند ربح +3%
    step_3_price: float  # عند ربح +5%


class TradePlan(BaseModel):
    symbol: str
    entry_price: float
    stop_loss_price: float
    stop_loss_distance_pct: float
    
    # أهداف جني الأرباح ونسب المخاطرة/العائد
    tp1_price: float
    tp1_gain_pct: float
    tp1_rr_ratio: float  # 1:2.0
    
    tp2_price: float
    tp2_gain_pct: float
    tp2_rr_ratio: float  # 1:3.5
    
    tp3_price: float
    tp3_gain_pct: float
    tp3_rr_ratio: float  # 1:5.5
    
    # التريلينج ستوب
    trailing: TrailingStopLevels
    
    # إدارة رأس المال
    position_size_usd: float
    dollar_risk_usd: float
    max_capital_risk_pct: float


class TradeMechanicsEngine:
    """Calculates all trade execution mechanics with tick-level precision."""

    def __init__(
        self,
        default_account_capital: float = 1000.0,
        risk_per_trade_usd: float = 20.0,
        max_risk_pct: float = 2.0
    ):
        self.default_account_capital = default_account_capital
        self.risk_per_trade_usd = risk_per_trade_usd
        self.max_risk_pct = max_risk_pct

    def build_trade_plan(
        self,
        symbol: str,
        entry_price: float,
        base_low_price: float,
        current_atr: float,
        account_capital: Optional[float] = None,
        dollar_risk: Optional[float] = None
    ) -> TradePlan:
        """Constructs the complete mathematical trade plan."""
        capital = account_capital or self.default_account_capital
        risk_usd = dollar_risk or self.risk_per_trade_usd

        # 1. حساب وقف الخسارة (Stop Loss): أسفل القاع بـ 0.5x ATR
        atr_buffer = 0.5 * current_atr if current_atr > 0 else (entry_price * 0.02)
        raw_sl = base_low_price - atr_buffer

        # حماية: يجب أن يكون الوقف دائماً أسفل سعر الدخول
        if raw_sl >= entry_price:
            raw_sl = entry_price * 0.90  # 10% وقف افتراضي في الحالات الشاذة

        sl_distance_price = entry_price - raw_sl
        sl_pct = (sl_distance_price / entry_price) * 100.0

        # 2. حساب الأهداف بنسب العائد إلى المخاطرة الصارمة (R:R)
        # TP1: 1:2.0
        tp1_price = entry_price + (sl_distance_price * 2.0)
        tp1_pct = ((tp1_price - entry_price) / entry_price) * 100.0

        # TP2: 1:3.5
        tp2_price = entry_price + (sl_distance_price * 3.5)
        tp2_pct = ((tp2_price - entry_price) / entry_price) * 100.0

        # TP3: 1:5.5
        tp3_price = entry_price + (sl_distance_price * 5.5)
        tp3_pct = ((tp3_price - entry_price) / entry_price) * 100.0

        # 3. حساب التريلينج ستوب الرقمي (Stepped Trailing Stop)
        act_price = entry_price + (0.5 * current_atr)
        step_1_sl = entry_price * 1.008  # تأمين بربح 0.8% عند وصول السعر إلى +2%
        step_2_sl = entry_price * 1.018  # تأمين بربح 1.8% عند وصول السعر إلى +3%
        step_3_sl = entry_price * 1.038  # تأمين بربح 3.8% عند وصول السعر إلى +5%

        trailing = TrailingStopLevels(
            activation_price=round(act_price, 6),
            trail_distance_pct=1.20,
            step_1_price=round(step_1_sl, 6),
            step_2_price=round(step_2_sl, 6),
            step_3_price=round(step_3_sl, 6)
        )

        # 4. حساب حجم الصفقة بالدولار (Position Sizing)
        # Position Size = Dollar Risk / (SL % / 100)
        sl_decimal = sl_pct / 100.0
        calculated_position = (risk_usd / sl_decimal) if sl_decimal > 0 else risk_usd

        return TradePlan(
            symbol=symbol,
            entry_price=round(entry_price, 6),
            stop_loss_price=round(raw_sl, 6),
            stop_loss_distance_pct=round(sl_pct, 2),
            tp1_price=round(tp1_price, 6),
            tp1_gain_pct=round(tp1_pct, 1),
            tp1_rr_ratio=2.0,
            tp2_price=round(tp2_price, 6),
            tp2_gain_pct=round(tp2_pct, 1),
            tp2_rr_ratio=3.5,
            tp3_price=round(tp3_price, 6),
            tp3_gain_pct=round(tp3_pct, 1),
            tp3_rr_ratio=5.5,
            trailing=trailing,
            position_size_usd=round(calculated_position, 2),
            dollar_risk_usd=round(risk_usd, 1),
            max_capital_risk_pct=self.max_risk_pct
        )