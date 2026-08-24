"""
Crypto Signal Bot - Trade Plan / Risk Engine v1
Phase 4

Purpose:
- Build a realistic LONG spot trade plan from closed-candle market data.
- Stop loss is structural first, ATR second.
- TP levels use structural resistance when available and ATR/R-multiples as fallback.
- Enforce minimum R:R and prevent targets below/too close to entry.
- Position sizing is optional and never required to calculate the plan.

This module does NOT place orders.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Optional, List, Dict, Any
import math


def _num(x):
    try:
        if x is None:
            return None
        x=float(x)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


@dataclass
class TradePlan:
    symbol: str
    direction: str
    entry: float
    stop_loss: float
    risk_per_unit: float
    risk_pct: float
    tp1: float
    tp2: float
    tp3: float
    rr_tp1: float
    rr_tp2: float
    rr_tp3: float
    valid: bool
    rejection_reason: Optional[str] = None
    stop_source: str = ""
    target_sources: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


class TradePlanEngine:
    """
    Spot LONG plan.

    Defaults are deliberately conservative:
      stop buffer = max(0.20 ATR, 0.15% entry)
      minimum TP1 R:R = 1.50
      preferred TP1 R:R = 2.00
      TP2 = 2.50R
      TP3 = 3.50R, capped by available resistance.
    """

    def __init__(
        self,
        min_rr_tp1: float = 1.50,
        preferred_rr_tp1: float = 2.00,
        rr_tp2: float = 2.50,
        rr_tp3: float = 3.50,
        atr_stop_multiplier: float = 1.20,
        structure_buffer_atr: float = 0.20,
        max_stop_pct: float = 8.0,
    ):
        self.min_rr_tp1=min_rr_tp1
        self.preferred_rr_tp1=preferred_rr_tp1
        self.rr_tp2=rr_tp2
        self.rr_tp3=rr_tp3
        self.atr_stop_multiplier=atr_stop_multiplier
        self.structure_buffer_atr=structure_buffer_atr
        self.max_stop_pct=max_stop_pct

    def _extract(self, data: Any):
        price=_num(getattr(data,"current_price",None))
        extra=getattr(data,"extra",{}) or {}
        mtf=extra.get("mtf_result") if isinstance(extra,dict) else None
        a4=None
        if isinstance(mtf,dict):
            analyses=mtf.get("analyses",{}) or {}
            a4=analyses.get("4H") or analyses.get("4h")
        elif mtf is not None:
            analyses=getattr(mtf,"analyses",{}) or {}
            a4=analyses.get("4H") or analyses.get("4h")

        swing_low=None
        if isinstance(a4,dict):
            swing_low=_num(a4.get("last_swing_low"))
        elif a4 is not None:
            swing_low=_num(getattr(a4,"last_swing_low",None))

        atr=_num(getattr(data,"atr",None))
        if atr is None:
            atr=_num(getattr(data,"atr_4h",None))
        if atr is None:
            atr_map=getattr(data,"atr_values",None)
            if isinstance(atr_map,dict):
                atr=_num(atr_map.get("4h") or atr_map.get("4H") or atr_map.get("1h"))

        resistances=[]
        for name in ("resistance_1","resistance_2","resistance_3","nearest_resistance",
                     "next_resistance","tp_resistance"):
            x=_num(getattr(data,name,None))
            if x is not None and x>price:
                resistances.append(x)

        raw=getattr(data,"resistance_levels",None)
        if isinstance(raw,(list,tuple)):
            resistances.extend(x for x in (_num(v) for v in raw) if x is not None and x>price)

        resistances=sorted(set(round(x,12) for x in resistances))
        return price, atr, swing_low, resistances

    def build_long_plan(self, data: Any) -> TradePlan:
        symbol=str(getattr(data,"symbol","UNKNOWN"))
        price,atr,swing_low,resistances=self._extract(data)
        warnings=[]
        sources=[]

        if price is None or price <= 0:
            return TradePlan(symbol,"LONG",0,0,0,0,0,0,0,0,0,0,False,"Invalid entry price")

        # Entry: current closed price. No chasing adjustment is hidden here.
        entry=price

        if atr is None or atr <= 0:
            return TradePlan(symbol,"LONG",entry,0,0,0,0,0,0,0,0,0,False,
                             "ATR is required for volatility validation")

        # Structural stop has priority. It must sit BELOW the confirmed swing.
        if swing_low is not None and swing_low < entry:
            buffer=max(atr*self.structure_buffer_atr, entry*0.0015)
            stop=swing_low-buffer
            stop_source="4H confirmed swing low + ATR buffer"
            sources.append(stop_source)
        else:
            stop=entry-atr*self.atr_stop_multiplier
            stop_source="ATR fallback"
            sources.append(stop_source)
            warnings.append("No valid 4H swing low below entry; ATR fallback used")

        risk=entry-stop
        if risk <= 0:
            return TradePlan(symbol,"LONG",entry,stop,0,0,0,0,0,0,0,0,False,
                             "Stop loss is not below entry",stop_source,sources,warnings)

        risk_pct=risk/entry*100
        if risk_pct > self.max_stop_pct:
            return TradePlan(symbol,"LONG",entry,stop,risk,risk_pct,0,0,0,0,0,0,False,
                             f"Stop distance {risk_pct:.2f}% exceeds {self.max_stop_pct:.2f}%",
                             stop_source,sources,warnings)

        # Minimum theoretical target required by risk/reward.
        min_tp1=entry+risk*self.min_rr_tp1
        preferred_tp1=entry+risk*self.preferred_rr_tp1

        # Structural resistance can cap a target, but never below the minimum RR.
        tps=[]
        for rr in (self.preferred_rr_tp1,self.rr_tp2,self.rr_tp3):
            theoretical=entry+risk*rr
            # nearest resistance above theoretical is used only if it still
            # provides the minimum RR for TP1.
            candidates=[r for r in resistances if r >= theoretical]
            target=candidates[0] if candidates else theoretical
            tps.append(target)

        tp1,tp2,tp3=tps

        # If a nearby resistance lies between entry and preferred TP1, TP1 can
        # use it only when it still passes the hard minimum RR.
        nearer=[r for r in resistances if r >= min_tp1]
        if nearer and nearer[0] < preferred_tp1:
            tp1=nearer[0]
            sources.append("Nearest resistance used for TP1")
        else:
            sources.append("R-multiple used for TP1")

        # Enforce monotonic targets.
        tp2=max(tp2,tp1+risk*0.50)
        tp3=max(tp3,tp2+risk*0.50)

        rr1=(tp1-entry)/risk
        rr2=(tp2-entry)/risk
        rr3=(tp3-entry)/risk

        if rr1 < self.min_rr_tp1:
            return TradePlan(symbol,"LONG",entry,stop,risk,risk_pct,tp1,tp2,tp3,
                             rr1,rr2,rr3,False,
                             f"TP1 R:R {rr1:.2f} below minimum {self.min_rr_tp1:.2f}",
                             stop_source,sources,warnings)

        return TradePlan(
            symbol=symbol,
            direction="LONG",
            entry=entry,
            stop_loss=stop,
            risk_per_unit=risk,
            risk_pct=risk_pct,
            tp1=tp1,tp2=tp2,tp3=tp3,
            rr_tp1=rr1,rr_tp2=rr2,rr_tp3=rr3,
            valid=True,
            stop_source=stop_source,
            target_sources=sources,
            warnings=warnings,
        )


@dataclass
class PositionSize:
    risk_amount: float
    quantity: float
    notional: float
    valid: bool
    reason: Optional[str] = None


def calculate_position_size(
    account_equity: float,
    risk_percent: float,
    entry: float,
    stop_loss: float,
    max_notional_percent: float = 100.0,
) -> PositionSize:
    """
    Spot sizing. Fees/slippage are intentionally not silently ignored by the
    caller: Phase 5 can incorporate historical execution costs.
    """
    equity=_num(account_equity)
    rp=_num(risk_percent)
    entry=_num(entry)
    stop=_num(stop_loss)

    if any(x is None for x in (equity,rp,entry,stop)) or equity<=0 or rp<=0 or entry<=0:
        return PositionSize(0,0,0,False,"Invalid sizing inputs")
    if stop>=entry:
        return PositionSize(0,0,0,False,"Stop must be below entry for LONG")

    risk_amount=equity*rp/100
    risk_per_unit=entry-stop
    qty=risk_amount/risk_per_unit
    notional=qty*entry
    max_notional=equity*max_notional_percent/100
    if notional>max_notional:
        qty=max_notional/entry
        notional=qty*entry

    return PositionSize(risk_amount,qty,notional,True)
