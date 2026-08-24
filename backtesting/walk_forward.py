"""
Phase 5 — walk-forward split utility.

This module only creates chronological train/test windows. It never shuffles
time-series data.
"""

def walk_forward_splits(items, train_size, test_size, step=None):
    if step is None:
        step=test_size
    n=len(items)
    start=0
    while start+train_size+test_size <= n:
        train=items[start:start+train_size]
        test=items[start+train_size:start+train_size+test_size]
        yield train,test
        start+=step
