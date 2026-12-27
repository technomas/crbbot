"""SQLite persistence for signals, outcomes, deduplication, and scan runs."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, tz=timezone.utc).isoformat()


class StateStore:
    def __init__(self, path: str = "data/scanner.db"):
        self.path = path
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                stage TEXT NOT NULL,
                grade TEXT NOT NULL,
                action TEXT NOT NULL,
                score REAL NOT NULL,
                regime TEXT NOT NULL,
                candle_ts INTEGER NOT NULL,
                entry REAL,
                invalidation REAL,
                targets TEXT,
                rr_net REAL,
                reasons TEXT,
                strengths TEXT,
                weaknesses TEXT,
                created_ts REAL NOT NULL,
                created_at TEXT NOT NULL,
                sent INTEGER NOT NULL DEFAULT 0,
                sent_at TEXT,
                status TEXT NOT NULL DEFAULT 'OPEN'
            );
            CREATE INDEX IF NOT EXISTS idx_signals_symbol_action_ts
                ON signals(symbol, action, created_ts);
            CREATE INDEX IF NOT EXISTS idx_signals_sent_created
                ON signals(sent, created_ts);
            CREATE TABLE IF NOT EXISTS outcomes (
                signal_id INTEGER NOT NULL,
                horizon_h INTEGER NOT NULL,
                asof_ts INTEGER NOT NULL,
                exit_price REAL,
                exit_reason TEXT,
                return_pct REAL,
                mfe_pct REAL,
                mae_pct REAL,
                hit_target INTEGER NOT NULL DEFAULT 0,
                hit_stop INTEGER NOT NULL DEFAULT 0,
                resolved_at TEXT NOT NULL,
                PRIMARY KEY (signal_id, horizon_h),
                FOREIGN KEY (signal_id) REFERENCES signals(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS scan_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                scanned INTEGER DEFAULT 0,
                buys INTEGER DEFAULT 0,
                watchlists INTEGER DEFAULT 0,
                sent INTEGER DEFAULT 0,
                dry_run INTEGER DEFAULT 1,
                errors INTEGER DEFAULT 0,
                summary TEXT
            );
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.commit()
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        self.conn.close()

    # ---------------- deduplication ----------------

    def is_duplicate(self, symbol: str, action: str, stage: str, now_ts: float | None = None, *,
                     buy_cooldown_hours: float = 24.0, watch_cooldown_hours: float = 6.0) -> bool:
        now = time.time() if now_ts is None else float(now_ts)
        if action == "BUY":
            cutoff = now - buy_cooldown_hours * 3600.0
            row = self.conn.execute(
                "SELECT 1 FROM signals WHERE symbol=? AND action='BUY' AND sent=1 AND created_ts>=? LIMIT 1",
                (symbol, cutoff),
            ).fetchone()
            return row is not None
        cutoff = now - watch_cooldown_hours * 3600.0
        row = self.conn.execute(
            "SELECT 1 FROM signals WHERE symbol=? AND action='WATCHLIST' AND stage=? AND sent=1 AND created_ts>=? LIMIT 1",
            (symbol, stage, cutoff),
        ).fetchone()
        return row is not None

    # ---------------- signal persistence ----------------

    def record_signal(self, decision: Any, feat: dict[str, Any], *, sent: bool = False,
                      now_ts: float | None = None, initial_status: str | None = None) -> int:
        now = time.time() if now_ts is None else float(now_ts)
        plan = decision.plan
        status = initial_status or ("SENT" if sent else "DRY_RUN")
        cur = self.conn.execute(
            """INSERT INTO signals(symbol, stage, grade, action, score, regime, candle_ts, entry,
                   invalidation, targets, rr_net, reasons, strengths, weaknesses, created_ts,
                   created_at, sent, sent_at, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                decision.symbol, decision.stage.value, decision.grade.value, decision.action.value,
                float(decision.score.final), decision.regime.value,
                int(feat.get("last_ts_1h") or feat.get("asof_ms") or 0),
                float(plan.entry) if plan else None,
                float(plan.invalidation) if plan else None,
                json.dumps(plan.targets) if plan else None,
                float(plan.rr_net_tp1) if plan else None,
                json.dumps(decision.reasons, ensure_ascii=False),
                json.dumps(decision.strengths, ensure_ascii=False),
                json.dumps(decision.weaknesses, ensure_ascii=False),
                now, _iso(now), 1 if sent else 0, _iso(now) if sent else None, status,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def mark_sent(self, signal_id: int, now_ts: float | None = None) -> None:
        now = time.time() if now_ts is None else float(now_ts)
        self.conn.execute(
            "UPDATE signals SET sent=1, sent_at=?, status='SENT', created_ts=? WHERE id=?",
            (_iso(now), now, signal_id),
        )
        self.conn.commit()

    def mark_status(self, signal_id: int, status: str) -> None:
        self.conn.execute("UPDATE signals SET status=? WHERE id=?", (status, signal_id))
        self.conn.commit()

    def open_sent_signals(self, limit: int = 200, horizons: list[int] | None = None) -> list[dict[str, Any]]:
        """Sent signals that still need outcome rows.

        When horizons are given, fully resolved signals are skipped so old rows
        cannot starve newer signals out of the limited batch.
        """
        if horizons:
            hs = sorted({int(h) for h in horizons})
            placeholders = ",".join("?" for _ in hs)
            rows = self.conn.execute(
                f"""SELECT * FROM signals s
                    WHERE s.sent=1 AND s.status='SENT'
                      AND (SELECT COUNT(DISTINCT o.horizon_h) FROM outcomes o
                           WHERE o.signal_id=s.id AND o.horizon_h IN ({placeholders})) < ?
                    ORDER BY s.created_ts ASC LIMIT ?""",
                (*hs, len(hs), limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM signals WHERE sent=1 AND status='SENT' ORDER BY created_ts ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_outcome(self, signal_id: int, horizon_h: int) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM outcomes WHERE signal_id=? AND horizon_h=?", (signal_id, horizon_h)
        ).fetchone()
        return row is not None

    def save_outcome(self, signal_id: int, horizon_h: int, asof_ts: int, exit_price: float | None,
                     exit_reason: str, return_pct: float | None, mfe_pct: float | None,
                     mae_pct: float | None, hit_target: bool, hit_stop: bool) -> None:
        self.conn.execute(
            """INSERT INTO outcomes(signal_id, horizon_h, asof_ts, exit_price, exit_reason,
                   return_pct, mfe_pct, mae_pct, hit_target, hit_stop, resolved_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(signal_id, horizon_h) DO UPDATE SET
                   asof_ts=excluded.asof_ts, exit_price=excluded.exit_price, exit_reason=excluded.exit_reason,
                   return_pct=excluded.return_pct, mfe_pct=excluded.mfe_pct, mae_pct=excluded.mae_pct,
                   hit_target=excluded.hit_target, hit_stop=excluded.hit_stop, resolved_at=excluded.resolved_at""",
            (signal_id, int(horizon_h), int(asof_ts), exit_price, exit_reason, return_pct, mfe_pct, mae_pct,
             1 if hit_target else 0, 1 if hit_stop else 0, _iso()),
        )
        self.conn.commit()

    # ---------------- scan run log ----------------

    def start_run(self, started_at: str, dry_run: bool) -> int:
        cur = self.conn.execute(
            "INSERT INTO scan_runs(started_at, dry_run) VALUES (?,?)", (started_at, 1 if dry_run else 0)
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, finished_at: str, scanned: int, buys: int, watchlists: int,
                   sent: int, errors: int, summary: dict[str, Any]) -> None:
        self.conn.execute(
            """UPDATE scan_runs SET finished_at=?, scanned=?, buys=?, watchlists=?, sent=?, errors=?, summary=?
               WHERE id=?""",
            (finished_at, scanned, buys, watchlists, sent, errors, json.dumps(summary, ensure_ascii=False), run_id),
        )
        self.conn.commit()
