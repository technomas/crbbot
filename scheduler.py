"""Optional local scheduler; GitHub Actions is the recommended scheduler."""
from __future__ import annotations
import time


def run_forever(job, interval_seconds=3600, sleep=time.sleep):
    """Run a scan, then wait. Exceptions are isolated so one scan cannot kill it."""
    while True:
        try:
            job()
        except Exception:
            import logging
            logging.getLogger(__name__).exception("scheduled scan failed")
        sleep(interval_seconds)