"""
Phase 5 validation metrics.
"""

from collections import defaultdict
from typing import Iterable, Dict, Any


def score_buckets(trades: Iterable[Dict[str,Any]]) -> Dict[str,dict]:
    groups=defaultdict(list)
    for t in trades:
        score=t.get("score")
        pnl=t.get("pnl_pct")
        if score is None or pnl is None:
            continue
        s=float(score)
        bucket=("95-100" if s>=95 else "90-94" if s>=90 else
                "85-89" if s>=85 else "80-84" if s>=80 else
                "70-79" if s>=70 else "<70")
        groups[bucket].append(float(pnl))

    result={}
    for k,v in groups.items():
        wins=[x for x in v if x>0]
        result[k]={
            "samples":len(v),
            "win_rate_pct":len(wins)/len(v)*100 if v else 0,
            "avg_pnl_pct":sum(v)/len(v) if v else 0,
        }
    return result


def max_consecutive_losses(trades):
    best=cur=0
    for t in trades:
        if float(t.get("pnl_amount",0))<=0:
            cur+=1
            best=max(best,cur)
        else:
            cur=0
    return best
