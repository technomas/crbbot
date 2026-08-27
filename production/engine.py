"""Production integration engine.

This module is the explicit bridge between the Phase 6 MEXC data layer and
Phase 3 scoring / Phase 4 risk / Phase 2 MTF analysis.

No order execution is implemented: this engine can only produce a SPOT LONG
recommendation and hand it to the Telegram delivery layer.
"""
from __future__ import annotations

import json
import logging
import math
import time
import urllib.request
from dataclasses import asdict, dataclass
from types import SimpleNamespace
from typing import Dict, List, Optional

from data.feed import MarketDataFeed
from data.models import Candle
from exchange.mexc import MEXCPublicClient
from indicators.market_structure import analyze_market_structure, detect_confirmed_pivots
from strategy.mtf import analyze_multi_timeframe
from strategy.risk_engine import TradePlanEngine
from strategy.scoring import ScoringEngine, SignalDecision

LOGGER = logging.getLogger(__name__)


def _ema(values: List[float], period: int) -> Optional[float]:
    if len(values) < period:
        return None
    k = 2.0 / (period + 1)
    value = sum(values[:period]) / period
    for x in values[period:]:
        value = x * k + value * (1.0 - k)
    return value


def _rsi(values: List[float], period: int = 14) -> Optional[float]:
    if len(values) <= period:
        return None
    gains=[]; losses=[]
    for a,b in zip(values[-period-1:-1], values[-period:]):
        d=b-a
        gains.append(max(d,0.0)); losses.append(max(-d,0.0))
    avg_gain=sum(gains)/period; avg_loss=sum(losses)/period
    if avg_loss == 0:
        return 100.0
    return 100.0 - (100.0/(1.0+avg_gain/avg_loss))


def _atr(candles: List[Candle], period: int = 14) -> Optional[float]:
    if len(candles) < period+1:
        return None
    trs=[]
    for prev,c in zip(candles[-period-1:-1], candles[-period:]):
        trs.append(max(c.high-c.low, abs(c.high-prev.close), abs(c.low-prev.close)))
    return sum(trs)/period


def _macd_hist(closes: List[float]) -> Optional[float]:
    fast=_ema(closes,12); slow=_ema(closes,26)
    if fast is None or slow is None:
        return None
    # Stable live approximation: current MACD minus a 9-period EMA of a
    # reconstructed MACD series over the available closes.
    macds=[]
    start=max(26,len(closes)-80)
    for i in range(start,len(closes)+1):
        f=_ema(closes[:i],12); s=_ema(closes[:i],26)
        if f is not None and s is not None: macds.append(f-s)
    if len(macds)<9: return None
    signal=_ema(macds,9)
    return macds[-1]-signal if signal is not None else None


def _stoch_k(candles: List[Candle], period: int=14) -> Optional[float]:
    if len(candles)<period: return None
    rows=candles[-period:]
    hi=max(c.high for c in rows); lo=min(c.low for c in rows)
    if hi==lo: return 50.0
    return (rows[-1].close-lo)/(hi-lo)*100.0


def _relative_volume(candles: List[Candle], period: int=20) -> Optional[float]:
    if len(candles)<period+1: return None
    avg=sum(c.volume for c in candles[-period-1:-1])/period
    return candles[-1].volume/avg if avg>0 else None


def _obv_trend(candles: List[Candle]) -> Optional[str]:
    if len(candles)<6: return None
    recent=0.0; prior=0.0
    for a,b in zip(candles[-6:-1], candles[-5:]):
        recent += b.volume if b.close>a.close else (-b.volume if b.close<a.close else 0)
    for a,b in zip(candles[-11:-6], candles[-10:-5]):
        prior += b.volume if b.close>a.close else (-b.volume if b.close<a.close else 0)
    if recent>prior*0.15: return "BULLISH"
    if recent<prior*-0.15: return "BEARISH"
    return "NEUTRAL"


def _ohlcv_dict(candles: List[Candle]) -> Dict[str,List[float]]:
    return {
        "opens":[c.open for c in candles],
        "highs":[c.high for c in candles],
        "lows":[c.low for c in candles],
        "closes":[c.close for c in candles],
        "volumes":[c.volume for c in candles],
    }


def _http_json(url: str, timeout: int=8):
    req=urllib.request.Request(url, headers={"User-Agent":"ProCryptoBot/9C"})
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class PublicContext:
    def __init__(self, timeout=8):
        self.timeout=timeout
        self._fear_greed=None
        self._dominance=None

    def fear_greed(self):
        if self._fear_greed is not None: return self._fear_greed
        try:
            d=_http_json("https://api.alternative.me/fng/?limit=1",self.timeout)
            self._fear_greed=int(d["data"][0]["value"])
        except Exception as e:
            LOGGER.warning("Fear & Greed unavailable: %s",e)
        return self._fear_greed

    def btc_dominance(self):
        if self._dominance is not None: return self._dominance
        try:
            d=_http_json("https://api.coingecko.com/api/v3/global",self.timeout)
            self._dominance=float(d["data"]["market_cap_percentage"]["btc"])
        except Exception as e:
            LOGGER.warning("BTC dominance unavailable: %s",e)
        return self._dominance


@dataclass
class ProductionSignal:
    symbol: str
    score: float
    confidence: float
    grade: str
    decision: str
    approved: bool
    market_regime: str
    reasons: List[str]
    warnings: List[str]
    trade_plan: Dict
    source_candle: int
    data_quality: float
    category_scores: Dict[str,float]
    history_profile: Dict = None

    def to_dict(self): return asdict(self)


class ProductionAnalyzer:
    TIMEFRAMES=("15m","1h","4h","1d","1w")
    LIMITS={"15m":300,"1h":300,"4h":300,"1d":300,"1w":150}
    
    # الحل الجذري: خفض الحدود الدنيا إلى الحد المطلق لتشغيل المؤشرات (مثل RSI 14)
    # هذا يمنع انهيار البوت عند فحص العملات الجديدة تماماً
    MANDATORY_MINIMUMS={"15m": 20, "1h": 20, "4h": 20}
    OPTIONAL_MINIMUMS={"1d": 10, "1w": 10}

    def __init__(self, client=None, scoring=None, risk=None, context=None):
        self.client=client or MEXCPublicClient()
        self.feed=MarketDataFeed(self.client)
        self.scoring=scoring or ScoringEngine()
        self.risk=risk or TradePlanEngine()
        self.context=context or PublicContext()
        self._btc_mtf=None

    def _fetch(self,symbol,now_ms):
        result={}
        history_profile={}
        missing=[]
        for tf in self.TIMEFRAMES:
            rows=self.client.klines(symbol,tf,self.LIMITS[tf],now_ms=now_ms,closed=True)
            available=len(rows)
            minimum=self.MANDATORY_MINIMUMS.get(tf, self.OPTIONAL_MINIMUMS.get(tf, 20))
            
            # الحل الجذري: تدهور أنيق (Graceful Degradation) بدلاً من إيقاف البرنامج
            if available < minimum:
                result[tf]=[]
                history_profile[tf]="UNAVAILABLE"
                missing.append(tf)
            else:
                result[tf]=rows
                history_profile[tf]="FULL" if tf in self.MANDATORY_MINIMUMS else "AVAILABLE"
                
        mode="FULL_HISTORY" if not missing else "ADAPTIVE_NEW_LISTING"
        return result, {"mode":mode,"profile":history_profile,"missing":missing}

    def _btc_regime(self,now_ms):
        if self._btc_mtf is not None: return self._btc_mtf
        btc,_=self._fetch("BTCUSDT",now_ms)
        mapped={"1W":_ohlcv_dict(btc["1w"]),"1D":_ohlcv_dict(btc["1d"]),
                "4H":_ohlcv_dict(btc["4h"]),"1H":_ohlcv_dict(btc["1h"]),
                "15M":_ohlcv_dict(btc["15m"])}
        self._btc_mtf=analyze_multi_timeframe(mapped)
        return self._btc_mtf

    def analyze(self,symbol,now_ms=None):
        now_ms=now_ms or int(time.time()*1000)
        symbol=symbol.upper().strip()
        candles,history=self._fetch(symbol,now_ms)
        
        # الحل الجذري: شبكة أمان لمنع انهيار البرنامج إذا كانت بيانات 15m فارغة تماماً
        if not candles.get("15m"):
            return ProductionSignal(
                symbol=symbol, score=0.0, confidence=0.0, grade="F",
                decision=SignalDecision.REJECTED.value, approved=False,
                market_regime="UNKNOWN", reasons=["Insufficient 15m data for new listing"],
                warnings=["Not enough 15m candles to perform even basic analysis"],
                trade_plan={}, source_candle=0, data_quality=0.0,
                category_scores={}, history_profile=history
            )
            
        mapped={}
        for key,tf in (("1W","1w"),("1D","1d"),("4H","4h"),("1H","1h"),("15M","15m")):
            if candles.get(tf):
                mapped[key]=_ohlcv_dict(candles[tf])
        mtf=analyze_multi_timeframe(mapped)
        
        # ... (أكمل باقي الدالة كما هي بدون تغيير من هنا) ...
        mapped={}
        for key,tf in (("1W","1w"),("1D","1d"),("4H","4h"),("1H","1h"),("15M","15m")):
            if candles.get(tf):
                mapped[key]=_ohlcv_dict(candles[tf])
        mtf=analyze_multi_timeframe(mapped)

        ticker=self.client.ticker_24h(symbol)
        price=float(candles["15m"][-1].close)
        quote_volume=float(ticker.get("quoteVolume",0) or 0)
        spread=self.client.spread_percent(symbol)

        ind={}
        for tf,rows in candles.items():
            closes=[c.close for c in rows]
            a=_atr(rows,14)
            ind[tf]={
                "ema_fast":_ema(closes,20), "ema_slow":_ema(closes,50),
                "rsi":_rsi(closes,14), "atr":a,
                "macd_hist":_macd_hist(closes), "stoch_k":_stoch_k(rows),
                "relative_volume":_relative_volume(rows),
            }

        s4=analyze_market_structure(
            [c.high for c in candles["4h"]],[c.low for c in candles["4h"]],
            [c.close for c in candles["4h"]],[c.volume for c in candles["4h"]]
        )
        pivots=detect_confirmed_pivots(
            [c.high for c in candles["4h"]],[c.low for c in candles["4h"]]
        )
        resistances=sorted({p.price for p in pivots if p.kind=="high" and p.price>price})[:6]

        btc_mtf=self._btc_regime(now_ms)
        btc_trend="BULLISH" if btc_mtf.aligned_bullish else ("BEARISH" if btc_mtf.aligned_bearish else "NEUTRAL")
        btc_dom=self.context.btc_dominance()
        fg=self.context.fear_greed()

        atr_4h=ind["4h"]["atr"]
        plan_input=SimpleNamespace(
            symbol=symbol,current_price=price,atr=atr_4h,atr_4h=atr_4h,atr_values={"4h":atr_4h},
            resistance_levels=resistances,
            extra={"mtf_result":mtf, "history_profile":history},
        )
        plan=self.risk.build_long_plan(plan_input)

        risk_rr=plan.rr_tp1 if plan.valid else None
        atr_pct=(atr_4h/price*100) if atr_4h and price else None
        oi=None; funding=None; liquidations=None
        spread_value=spread
        md=SimpleNamespace(
            symbol=symbol,current_price=price,quote_volume_24h=quote_volume,
            volume=quote_volume,spread=spread_value,listing_days=None,
            btc_trend=btc_trend,btc_dominance=btc_dom,btc_dominance_change_24h=None,
            fear_greed=fg,open_interest_change_24h=oi,funding_rate=funding,
            liquidations_24h=liquidations,risk_reward_tp1=risk_rr,
            atr_percent=atr_pct,obv_trend=_obv_trend(candles["1h"]),
            relative_volume=ind["1h"]["relative_volume"],
            ema_fast={k:v["ema_fast"] for k,v in ind.items()},
            ema_slow={k:v["ema_slow"] for k,v in ind.items()},
            rsi={k:v["rsi"] for k,v in ind.items()},
            macd_hist={k:v["macd_hist"] for k,v in ind.items()},
            stoch_k={k:v["stoch_k"] for k,v in ind.items()},
            atr_values={k:v["atr"] for k,v in ind.items()},
            higher_high=s4.higher_high,higher_low=s4.higher_low,
            extra={"mtf_result":mtf, "history_profile":history},
        )
        score=self.scoring.evaluate_signal(md)
        approved=(score.decision==SignalDecision.APPROVED.value and mtf.aligned_bullish and plan.valid)
        decision=SignalDecision.APPROVED.value if approved else SignalDecision.REJECTED.value
        reasons=list(score.reasons)
        warnings=list(score.warnings)+list(plan.warnings)
        if not mtf.aligned_bullish: warnings.append("Mandatory gate: MTF is not bullishly aligned")
        if not plan.valid: warnings.append(f"Mandatory gate: invalid trade plan: {plan.rejection_reason}")

        if history["mode"] != "FULL_HISTORY":
            reasons.insert(0, "🔥 Adaptive new-listing analysis: " + ", ".join(
                f"{tf} available" for tf, status in history["profile"].items() if status != "UNAVAILABLE"
            ))
            warnings.append(
                "Limited higher-timeframe history: " + ", ".join(history["missing"]) +
                "; signal evaluated without unavailable timeframes"
            )

        return ProductionSignal(
            symbol=symbol,score=score.final_score,confidence=score.confidence*100,
            grade=score.grade,decision=decision,approved=approved,
            market_regime=mtf.analyses.get("4H").trend if mtf.analyses.get("4H") else btc_trend,
            reasons=reasons,warnings=warnings,trade_plan=plan.to_dict(),
            source_candle=candles["15m"][-1].timestamp,
            data_quality=score.data_quality,category_scores=score.category_scores,
            history_profile=history,
        )
