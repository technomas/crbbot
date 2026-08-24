"""
Phase 3 scoring calibration helpers.

These utilities do not optimize weights. They summarize historical outcomes
by score bucket so weights can later be validated without look-ahead.
"""

from collections import defaultdict
from typing import Iterable, Dict, Any


def bucket_score(score: float) -> str:
    s=float(score)
    if s >= 95: return "95-100"
    if s >= 90: return "90-94"
    if s >= 85: return "85-89"
    if s >= 80: return "80-84"
    if s >= 70: return "70-79"
    return "<70"


def summarize_outcomes(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    buckets=defaultdict(list)
    for row in rows:
        if row.get("final_score") is None or row.get("outcome") is None:
            continue
        buckets[bucket_score(row["final_score"])].append(float(row["outcome"]))
    out={}
    for bucket, vals in buckets.items():
        out[bucket]={
            "samples": float(len(vals)),
            "win_rate": sum(v>0 for v in vals)/len(vals) if vals else 0.0,
            "avg_outcome": sum(vals)/len(vals) if vals else 0.0,
        }
    return out
