"""
Crypto Signal Bot - Scoring Engine v3
Phase 3: calibrated, non-double-counted scoring + confidence + data quality.

Design:
- Score is evidence strength, not a probability.
- Missing data never earns positive points.
- Correlated evidence is grouped into capped categories.
- MTF result from Phase 2 is consumed; it is NOT recalculated here.
- Confidence is separate from score.
- Data quality is separate from score.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
import math
import logging

logger = logging.getLogger(__name__)


class SignalDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    WATCH = "WATCH"


class SignalGrade(str, Enum):
    A_PLUS = "A+"
    A = "A"
    B = "B"
    C = "C"
    REJECT = "REJECT"


@dataclass
class ScoreResult:
    final_score: float
    confidence: float
    data_quality: float
    grade: str
    decision: str
    category_scores: Dict[str, float] = field(default_factory=dict)
    raw_evidence: Dict[str, Any] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _num(x) -> Optional[float]:
    try:
        if x is None:
            return None
        x=float(x)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _get(obj: Any, name: str, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _nested(obj: Any, *names, default=None):
    cur=obj
    for name in names:
        cur=_get(cur,name,None)
        if cur is None:
            return default
    return cur


def _clip(x, lo=0.0, hi=100.0):
    return max(lo,min(hi,float(x)))


class ScoringEngine:
    """
    Phase 3 scoring model.

    Maximum score = 100:
      Market Regime       12
      Trend/MTF           20
      Structure           18
      Momentum             12
      Volume               10
      Derivatives           8
      Risk                 12
      Coin Quality          8
    """

    CATEGORY_MAX = {
        "Market_Regime": 12.0,
        "Trend_MTF": 20.0,
        "Structure": 18.0,
        "Momentum": 12.0,
        "Volume": 10.0,
        "Derivatives": 8.0,
        "Risk": 12.0,
        "Coin_Quality": 8.0,
    }

    REQUIRED_TIMEFRAMES = ("15m", "1h", "4h", "1d")
    OPTIONAL_TIMEFRAME = "1w"

    def __init__(
        self,
        approval_threshold: float = 80.0,
        watch_threshold: float = 70.0,
        min_confidence: float = 0.65,
        min_data_quality: float = 0.80,
    ):
        self.approval_threshold=approval_threshold
        self.watch_threshold=watch_threshold
        self.min_confidence=min_confidence
        self.min_data_quality=min_data_quality

    # -------------------- generic helpers --------------------

    def _tf_value(self, data, container_name, tf, default=None):
        container=_get(data,container_name,{})
        if isinstance(container,dict):
            return container.get(tf, container.get(tf.lower(), default))
        return default

    def _current_price(self,data):
        return _num(_get(data,"current_price"))

    def _score_grade(self,score,confidence,data_quality,decision):
        if decision == SignalDecision.REJECTED.value:
            return SignalGrade.REJECT.value
        effective = score * (0.55 + 0.45*confidence) * (0.70 + 0.30*data_quality)
        if effective >= 90 and confidence >= .80 and data_quality >= .90: return SignalGrade.A_PLUS.value
        if effective >= 85 and confidence >= .75: return SignalGrade.A.value
        if effective >= 78 and confidence >= .70: return SignalGrade.B.value
        if effective >= 70: return SignalGrade.C.value
        return SignalGrade.REJECT.value

    # -------------------- data quality --------------------

    def calculate_data_quality(self,data) -> Tuple[float,List[str]]:
        checks=[]
        weights=[]

        # Required market price
        checks.append(("price", self._current_price(data) is not None, 1.5))

        # Adaptive history: 15m/1h/4h are mandatory for the new-listing
        # profile. 1d/1w are optional when the exchange has not accumulated
        # enough candles yet.
        history=_get(_get(data,"extra",{}) or {},"history_profile",{})
        adaptive=isinstance(history,dict) and history.get("mode")=="ADAPTIVE_NEW_LISTING"
        required_tfs=("15m","1h","4h") if adaptive else self.REQUIRED_TIMEFRAMES
        optional_tfs=("1d","1w") if adaptive else ()
        for tf in required_tfs:
            found=False
            for container in ("ema_fast","ema_slow","rsi","atr","closes","close"):
                v=self._tf_value(data,container,tf,None)
                if v is not None:
                    found=True; break
            checks.append((tf,found,1.0))
        # Optional higher timeframes are intentionally not part of the
        # completeness denominator for adaptive/new-listing analysis. Their
        # absence is surfaced in the signal warnings, never converted into a
        # synthetic bearish value or an automatic rejection.

        # Optional external context
        for name in ("funding_rate","open_interest_change_24h","btc_dominance",
                     "fear_greed","spread","volume","relative_volume"):
            checks.append((name,_num(_get(data,name)) is not None,0.5))

        total=sum(w for _,_,w in checks)
        got=sum(w for _,ok,w in checks if ok)
        q=got/total if total else 0.0
        warnings=[f"Missing data: {name}" for name,ok,_ in checks if not ok]
        return round(_clip(q,0,1),4),warnings

    # -------------------- category scoring --------------------

    def score_market_regime(self,data):
        score=0.0; reasons=[]
        btc_trend=_get(data,"btc_trend")
        if isinstance(btc_trend,str):
            t=btc_trend.upper()
            if "BULL" in t:
                score+=5; reasons.append("BTC regime bullish")
            elif "BEAR" in t:
                score+=0; reasons.append("BTC regime bearish")
            else:
                score+=2.5; reasons.append("BTC regime neutral")
        else:
            reasons.append("BTC regime unavailable")

        dom=_num(_get(data,"btc_dominance_change_24h"))
        if dom is not None:
            if dom < 0: score+=3; reasons.append("BTC dominance falling: altcoin-friendly")
            elif dom <= .5: score+=1.5; reasons.append("BTC dominance stable")
            else: reasons.append("BTC dominance rising: altcoin headwind")
        else: reasons.append("BTC dominance change unavailable")

        fg=_num(_get(data,"fear_greed"))
        if fg is not None:
            if 35 <= fg <= 70:
                score+=4; reasons.append("Sentiment in tradable zone")
            elif fg < 20:
                score+=1; reasons.append("Extreme fear: high risk")
            elif fg > 85:
                score+=1; reasons.append("Extreme greed: late-cycle risk")
            else:
                score+=2
        else: reasons.append("Fear & Greed unavailable")
        return min(score,12),reasons

    def score_trend_mtf(self,data):
        score=0.0; reasons=[]
        mtf=_get(data,"extra",{})
        mtf_result=mtf.get("mtf_result") if isinstance(mtf,dict) else None

        # Phase 2 result may be dict or object.
        if mtf_result:
            bull=bool(_get(mtf_result,"aligned_bullish",False))
            bear=bool(_get(mtf_result,"aligned_bearish",False))
            conf=_num(_get(mtf_result,"confidence")) or 0
            if bull:
                score+=14*max(.75,conf); reasons.append("Unified MTF bullish alignment")
            elif bear:
                score+=0; reasons.append("Unified MTF bearish conflict")
            else:
                score+=6*conf; reasons.append("MTF mixed/partial alignment")
            analyses=_get(mtf_result,"analyses",{}) or {}
            if isinstance(analyses,dict):
                for tf in ("1W","1D","4H","1H","15M"):
                    a=analyses.get(tf) or analyses.get(tf.lower())
                    if isinstance(a,dict):
                        tr=str(a.get("trend","")).upper()
                    else:
                        tr=str(_get(a,"trend","")).upper()
                    if "BULL" in tr: reasons.append(f"{tf}: bullish")
                    elif "BEAR" in tr: reasons.append(f"{tf}: bearish")
        else:
            # Compatibility fallback: EMA evidence, capped to avoid double counting.
            bullish=0; bearish=0
            for tf in ("1d","4h","1h","15m"):
                ef=_num(self._tf_value(data,"ema_fast",tf))
                es=_num(self._tf_value(data,"ema_slow",tf))
                p=self._current_price(data)
                if ef is not None and es is not None and p is not None:
                    if p>ef>es: bullish+=1
                    elif p<ef<es: bearish+=1
            if bullish>=3:
                score=10; reasons.append("EMA trend alignment bullish")
            elif bullish>=2 and bearish<=1:
                score=7; reasons.append("Moderate bullish EMA alignment")
            elif bearish>=3:
                score=0; reasons.append("EMA trend bearish")
            else:
                score=3; reasons.append("Mixed EMA trend")
        return min(score,20),reasons

    def score_structure(self,data):
        score=0.0; reasons=[]
        extra=_get(data,"extra",{}) or {}
        mtf=extra.get("mtf_result") if isinstance(extra,dict) else None
        analyses=_get(mtf,"analyses",{}) if mtf else {}
        # Use only the 4H structure as the primary trigger to avoid counting
        # the same BOS across all timeframes multiple times.
        a=(analyses.get("4H") if isinstance(analyses,dict) else None) or (analyses.get("4h") if isinstance(analyses,dict) else None)
        if a:
            bos_up=bool(_get(a,"bos_up",False))
            sweep_low=bool(_get(a,"sweep_low",False))
            if bos_up:
                score+=8; reasons.append("Confirmed 4H bullish BOS")
            if sweep_low:
                score+=7; reasons.append("Confirmed 4H liquidity sweep + reclaim")
        else:
            reasons.append("Unified 4H structure unavailable")

        # HH/HL evidence is a supporting feature, not another full trend score.
        hh=bool(_get(data,"higher_high",False))
        hl=bool(_get(data,"higher_low",False))
        if hh and hl:
            score+=3; reasons.append("HH + HL structure")
        elif hh or hl:
            score+=1.5; reasons.append("Partial bullish structure")
        return min(score,18),reasons

    def score_momentum(self,data):
        score=0.0; reasons=[]
        rsi=_num(self._tf_value(data,"rsi","1h"))
        if rsi is not None:
            if 45 <= rsi <= 60:
                score+=4; reasons.append("1H RSI in bullish recovery zone")
            elif 40 <= rsi < 45:
                score+=2; reasons.append("1H RSI recovering from weak zone")
            elif rsi > 70:
                score+=1; reasons.append("1H RSI overbought risk")
        else: reasons.append("1H RSI unavailable")

        macd_hist=_num(self._tf_value(data,"macd_hist","1h"))
        if macd_hist is not None:
            if macd_hist>0:
                score+=4; reasons.append("1H MACD histogram positive")
            else:
                reasons.append("1H MACD histogram negative")
        else: reasons.append("1H MACD unavailable")

        stoch=_num(self._tf_value(data,"stoch_k","1h"))
        if stoch is not None:
            if 20 <= stoch <= 70:
                score+=4; reasons.append("1H stochastic supports continuation")
            elif stoch < 20:
                score+=2; reasons.append("1H stochastic oversold recovery")
        else: reasons.append("1H stochastic unavailable")
        return min(score,12),reasons

    def score_volume(self,data):
        score=0.0; reasons=[]
        rvol=_num(_get(data,"relative_volume"))
        if rvol is None:
            rvol=_num(self._tf_value(data,"relative_volume","1h"))
        if rvol is not None:
            if rvol>=2: score+=6; reasons.append("Strong relative volume expansion")
            elif rvol>=1.3: score+=4; reasons.append("Above-average relative volume")
            elif rvol>=1: score+=2
        else: reasons.append("Relative volume unavailable")

        obv=_get(data,"obv_trend")
        if isinstance(obv,str):
            if obv.upper() in ("BULLISH","UP","RISING"):
                score+=4; reasons.append("OBV trend bullish")
            elif obv.upper() in ("NEUTRAL","FLAT"):
                score+=2
        elif _num(obv) is not None and _num(obv)>0:
            score+=4; reasons.append("OBV positive")
        else: reasons.append("OBV unavailable")
        return min(score,10),reasons

    def score_derivatives(self,data):
        score=0.0; reasons=[]
        oi=_num(_get(data,"open_interest_change_24h"))
        if oi is not None:
            if oi>=5: score+=3; reasons.append("OI expanding strongly")
            elif oi>0: score+=2; reasons.append("OI expanding")
            elif oi< -5: score+=0; reasons.append("OI contracting strongly")
            else: score+=1
        else: reasons.append("OI change unavailable")

        funding=_num(_get(data,"funding_rate"))
        if funding is not None:
            # For spot signals, extreme positive funding is a risk, not a buy bonus.
            if -0.01 <= funding <= 0.03:
                score+=3; reasons.append("Funding not excessively crowded")
            elif funding > .08:
                score+=0; reasons.append("Funding excessively positive")
            else:
                score+=1.5
        else: reasons.append("Funding unavailable")

        liq=_num(_get(data,"liquidations_24h"))
        if liq is not None and liq>0:
            score+=2; reasons.append("Liquidation activity available")
        else: reasons.append("Liquidation cluster unavailable")
        return min(score,8),reasons

    def score_risk(self,data):
        score=0.0; reasons=[]
        rr=_num(_get(data,"risk_reward_tp1"))
        if rr is not None:
            if rr>=3: score+=6; reasons.append("Excellent TP1 risk/reward")
            elif rr>=2: score+=4; reasons.append("Acceptable TP1 risk/reward")
            elif rr>=1.5: score+=2
        else: reasons.append("Risk/reward unavailable")

        atr_pct=_num(_get(data,"atr_percent"))
        if atr_pct is None:
            atr_pct=_num(_get(data,"atr_pct"))
        if atr_pct is not None:
            if 0.5 <= atr_pct <= 6:
                score+=4; reasons.append("ATR volatility within preferred range")
            elif atr_pct <= 10:
                score+=2; reasons.append("Elevated volatility")
        else: reasons.append("ATR volatility unavailable")

        spread=_num(_get(data,"spread"))
        if spread is not None:
            if spread <= .10: score+=2; reasons.append("Tight spread")
            elif spread <= .30: score+=1; reasons.append("Acceptable spread")
        else: reasons.append("Spread unavailable")
        return min(score,12),reasons

    def score_coin_quality(self,data):
        score=0.0; reasons=[]
        vol=_num(_get(data,"quote_volume_24h"))
        if vol is not None:
            if vol>=50_000_000: score+=4
            elif vol>=10_000_000: score+=3
            elif vol>=2_000_000: score+=1.5
            reasons.append("24H liquidity evaluated")
        else: reasons.append("24H quote volume unavailable")

        spread=_num(_get(data,"spread"))
        if spread is not None:
            if spread<=.10: score+=2
            elif spread<=.30: score+=1
        else: reasons.append("Spread unavailable")

        listing=_num(_get(data,"listing_days"))
        if listing is not None:
            if listing>=90: score+=2
            elif listing>=30: score+=1
            else: reasons.append("Young listing")
        else: reasons.append("Listing age unavailable")
        return min(score,8),reasons

    # -------------------- main --------------------

    def evaluate_components(self,data) -> ScoreResult:
        dq,warnings=self.calculate_data_quality(data)

        funcs=[
            ("Market_Regime",self.score_market_regime),
            ("Trend_MTF",self.score_trend_mtf),
            ("Structure",self.score_structure),
            ("Momentum",self.score_momentum),
            ("Volume",self.score_volume),
            ("Derivatives",self.score_derivatives),
            ("Risk",self.score_risk),
            ("Coin_Quality",self.score_coin_quality),
        ]
        categories={}
        reasons=[]
        for name,fn in funcs:
            val,rs=fn(data)
            categories[name]=round(min(max(val,0),self.CATEGORY_MAX[name]),2)
            reasons.extend(rs)

        raw_total=sum(categories.values())
        score=round(_clip(raw_total),2)

        # Confidence measures agreement and completeness. It is deliberately
        # not identical to score.
        positive_categories=sum(v>0.60*self.CATEGORY_MAX[k] for k,v in categories.items())
        agreement=positive_categories/len(categories)
        confidence=round(_clip(
            0.45*agreement + 0.35*dq + 0.20*min(categories["Trend_MTF"]/20,1),
            0,1
        ),4)

        if dq < self.min_data_quality:
            decision=SignalDecision.REJECTED.value
            warnings.append(f"Data quality {dq:.0%} below required {self.min_data_quality:.0%}")
        elif score >= self.approval_threshold and confidence >= self.min_confidence:
            decision=SignalDecision.APPROVED.value
        elif score >= self.watch_threshold:
            decision=SignalDecision.WATCH.value
        else:
            decision=SignalDecision.REJECTED.value

        grade=self._score_grade(score,confidence,dq,decision)

        return ScoreResult(
            final_score=score,
            confidence=confidence,
            data_quality=dq,
            grade=grade,
            decision=decision,
            category_scores=categories,
            raw_evidence={},
            reasons=reasons,
            warnings=warnings,
        )

    def evaluate_signal(self,data):
        """
        Compatibility wrapper.

        If the legacy project SignalResult exists, populate common fields.
        Otherwise return ScoreResult.
        """
        result=self.evaluate_components(data)

        # Keep output simple and stable for Phase 4 integration.
        result.raw_evidence["symbol"]=_get(data,"symbol")
        result.raw_evidence["price"]=_get(data,"current_price")
        return result
