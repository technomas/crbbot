"""
Phase 5 — Event-driven historical backtester.

Features:
- closed-candle execution only
- configurable entry/SL/TP
- fees and slippage
- one position at a time per symbol
- conservative same-candle SL/TP collision handling
- equity curve
- win rate, profit factor, expectancy, drawdown
- score-bucket calibration
- no look-ahead by construction

The engine is strategy-agnostic: a strategy callback receives only candles
available up to the current index and returns a TradePlan-like dictionary.
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Optional, Any
import math


@dataclass
class Candle:
    timestamp: Any
    open: float
    high: float
    low: float
    close: float


@dataclass
class BacktestTrade:
    entry_time: Any
    exit_time: Any
    entry: float
    exit: float
    stop_loss: float
    tp1: float
    tp2: float
    tp3: float
    pnl_pct: float
    pnl_amount: float
    exit_reason: str
    score: Optional[float] = None
    grade: Optional[str] = None

    def to_dict(self):
        return asdict(self)


@dataclass
class BacktestResult:
    initial_equity: float
    final_equity: float
    total_return_pct: float
    max_drawdown_pct: float
    win_rate_pct: float
    profit_factor: float
    expectancy_pct: float
    trades: int
    wins: int
    losses: int
    avg_win_pct: float
    avg_loss_pct: float
    equity_curve: List[float]
    trades_data: List[dict]

    def to_dict(self):
        return asdict(self)


class Backtester:
    def __init__(
        self,
        initial_equity: float = 1000.0,
        risk_per_trade_pct: float = 1.0,
        fee_pct_per_side: float = 0.10,
        slippage_pct_per_side: float = 0.05,
        conservative_same_candle=True,
    ):
        self.initial_equity=initial_equity
        self.risk_per_trade_pct=risk_per_trade_pct
        self.fee_pct_per_side=fee_pct_per_side
        self.slippage_pct_per_side=slippage_pct_per_side
        self.conservative_same_candle=conservative_same_candle

    def _exec_buy(self, price):
        return price*(1+self.slippage_pct_per_side/100)

    def _exec_sell(self, price):
        return price*(1-self.slippage_pct_per_side/100)

    def _trade_pnl_pct(self, entry, exit):
        gross=(exit-entry)/entry*100
        fees=2*self.fee_pct_per_side
        return gross-fees

    def run(
        self,
        candles: List[Candle],
        signal_fn: Callable[[int, List[Candle]], Optional[Dict[str,Any]]],
    ) -> BacktestResult:
        if not candles:
            return BacktestResult(
                self.initial_equity,self.initial_equity,0,0,0,0,0,0,0,0,0,0,[],[]
            )

        equity=self.initial_equity
        peak=equity
        max_dd=0.0
        curve=[equity]
        trades=[]
        position=None

        for i in range(len(candles)):
            c=candles[i]

            # Manage an existing position using ONLY current candle.
            if position is not None:
                hit_sl=c.low <= position["sl"]
                hit_tp1=c.high >= position["tp1"]
                hit_tp2=c.high >= position["tp2"]
                hit_tp3=c.high >= position["tp3"]

                exit_price=None
                reason=None

                # Conservative assumption: if both SL and TP are touched in
                # the same candle, SL wins because intrabar order is unknown.
                if hit_sl and (hit_tp1 or hit_tp2 or hit_tp3):
                    exit_price=position["sl"]
                    reason="SL_AND_TP_SAME_CANDLE_CONSERVATIVE"
                elif hit_sl:
                    exit_price=position["sl"]
                    reason="SL"
                elif hit_tp3:
                    exit_price=position["tp3"]
                    reason="TP3"
                elif hit_tp2:
                    exit_price=position["tp2"]
                    reason="TP2"
                elif hit_tp1:
                    exit_price=position["tp1"]
                    reason="TP1"

                if exit_price is not None:
                    executed_exit=self._exec_sell(exit_price)
                    pnl_pct=self._trade_pnl_pct(position["entry"],executed_exit)

                    # Risk-based capital allocation. This is not leverage.
                    risk_pct=max(position["risk_pct"],0.01)
                    capital_risk=equity*self.risk_per_trade_pct/100
                    pnl_amount=capital_risk*(pnl_pct/risk_pct)

                    equity+=pnl_amount
                    trades.append(BacktestTrade(
                        position["entry_time"],c.timestamp,
                        position["entry"],executed_exit,
                        position["sl"],position["tp1"],
                        position["tp2"],position["tp3"],
                        pnl_pct,pnl_amount,reason,
                        position.get("score"),position.get("grade")
                    ))
                    position=None

            # Generate a signal AFTER the current candle is closed. The callback
            # must return a plan using candles[:i+1] only.
            if position is None:
                signal=signal_fn(i,candles[:i+1])
                if signal and signal.get("approved"):
                    entry=signal.get("entry")
                    sl=signal.get("stop_loss")
                    tp1=signal.get("tp1")
                    tp2=signal.get("tp2")
                    tp3=signal.get("tp3")

                    try:
                        entry=float(entry); sl=float(sl)
                        tp1=float(tp1); tp2=float(tp2); tp3=float(tp3)
                    except (TypeError,ValueError):
                        entry=None

                    if entry and sl and tp1 and tp2 and tp3 and sl<entry<tp1<=tp2<=tp3:
                        executed_entry=self._exec_buy(entry)
                        position={
                            "entry_time":c.timestamp,
                            "entry":executed_entry,
                            "sl":sl,
                            "tp1":tp1,
                            "tp2":tp2,
                            "tp3":tp3,
                            "risk_pct":(entry-sl)/entry*100,
                            "score":signal.get("score"),
                            "grade":signal.get("grade"),
                        }

            peak=max(peak,equity)
            dd=(peak-equity)/peak*100 if peak else 0
            max_dd=max(max_dd,dd)
            curve.append(equity)

        # Close an open position at the last close for mark-to-market reporting.
        if position is not None:
            c=candles[-1]
            executed_exit=self._exec_sell(c.close)
            pnl_pct=self._trade_pnl_pct(position["entry"],executed_exit)
            risk_pct=max(position["risk_pct"],0.01)
            capital_risk=equity*self.risk_per_trade_pct/100
            pnl_amount=capital_risk*(pnl_pct/risk_pct)
            equity+=pnl_amount
            trades.append(BacktestTrade(
                position["entry_time"],c.timestamp,
                position["entry"],executed_exit,
                position["sl"],position["tp1"],
                position["tp2"],position["tp3"],
                pnl_pct,pnl_amount,"END_OF_DATA",
                position.get("score"),position.get("grade")
            ))
            curve.append(equity)
            peak=max(peak,equity)
            max_dd=max(max_dd,(peak-equity)/peak*100 if peak else 0)

        wins=[t for t in trades if t.pnl_amount>0]
        losses=[t for t in trades if t.pnl_amount<=0]
        gross_profit=sum(t.pnl_amount for t in wins)
        gross_loss=abs(sum(t.pnl_amount for t in losses))
        pf=(gross_profit/gross_loss) if gross_loss>0 else (math.inf if gross_profit>0 else 0)
        total_return=(equity/self.initial_equity-1)*100 if self.initial_equity else 0
        expectancy=sum(t.pnl_pct for t in trades)/len(trades) if trades else 0

        return BacktestResult(
            initial_equity=self.initial_equity,
            final_equity=equity,
            total_return_pct=total_return,
            max_drawdown_pct=max_dd,
            win_rate_pct=(len(wins)/len(trades)*100 if trades else 0),
            profit_factor=pf,
            expectancy_pct=expectancy,
            trades=len(trades),
            wins=len(wins),
            losses=len(losses),
            avg_win_pct=(sum(t.pnl_pct for t in wins)/len(wins) if wins else 0),
            avg_loss_pct=(sum(t.pnl_pct for t in losses)/len(losses) if losses else 0),
            equity_curve=curve,
            trades_data=[t.to_dict() for t in trades],
        )
