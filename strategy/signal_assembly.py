"""
Phase 4 signal assembly.

Scoring decides whether a candidate deserves a trade plan.
Risk engine decides whether the trade geometry itself is valid.
"""

from dataclasses import dataclass, asdict
from typing import Any, Optional


@dataclass
class FinalSignal:
    approved: bool
    score: float
    confidence: float
    grade: str
    decision: str
    trade_plan: Optional[dict]
    reasons: list
    warnings: list

    def to_dict(self):
        return asdict(self)


def build_final_signal(score_result: Any, data: Any, risk_engine: Any) -> FinalSignal:
    reasons=list(getattr(score_result,"reasons",[]) or [])
    warnings=list(getattr(score_result,"warnings",[]) or [])

    if getattr(score_result,"decision","REJECTED") != "APPROVED":
        return FinalSignal(False,
                           float(getattr(score_result,"final_score",0)),
                           float(getattr(score_result,"confidence",0)),
                           str(getattr(score_result,"grade","REJECT")),
                           str(getattr(score_result,"decision","REJECTED")),
                           None,reasons,warnings+["Scoring decision did not approve trade"])

    plan=risk_engine.build_long_plan(data)
    if not plan.valid:
        warnings.extend(plan.warnings)
        warnings.append(plan.rejection_reason or "Invalid trade geometry")
        return FinalSignal(False,
                           float(getattr(score_result,"final_score",0)),
                           float(getattr(score_result,"confidence",0)),
                           str(getattr(score_result,"grade","REJECT")),
                           "REJECTED_RISK",
                           plan.to_dict(),reasons,warnings)

    return FinalSignal(True,
                       float(getattr(score_result,"final_score",0)),
                       float(getattr(score_result,"confidence",0)),
                       str(getattr(score_result,"grade","REJECT")),
                       "APPROVED",
                       plan.to_dict(),reasons,warnings)
