"""Health and readiness checks suitable for CI logs or a cron smoke test."""
from dataclasses import dataclass
import time


@dataclass
class HealthStatus:
    ok: bool
    checks: dict
    checked_at: float

    def to_dict(self):
        return {"ok": self.ok, "checks": self.checks, "checked_at": self.checked_at}


def check_health(pipeline, notifier):
    checks = {
        "pipeline": pipeline is not None,
        "telegram_configured": bool(getattr(notifier, "token", None) and getattr(notifier, "chat_id", None)),
    }
    return HealthStatus(all(checks.values()), checks, time.time())