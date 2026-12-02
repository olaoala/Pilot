"""Scheduled tasks: the stored instruction is the authorisation.

When the task contacts other people, the exact content and recipients are fixed
when the schedule is created, and each run goes through the gate against that
reusable `schedule` authorisation. Changing the content needs a new schedule.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from .gate import ApprovalGate, GateBlocked


class Scheduler:
    def __init__(self, conn: sqlite3.Connection, gate: ApprovalGate):
        self.conn, self.gate = conn, gate
        conn.execute("""CREATE TABLE IF NOT EXISTS schedules (
            id TEXT PRIMARY KEY, tool TEXT, args_json TEXT, auth_id TEXT,
            next_run TEXT, interval_seconds INTEGER, active INTEGER DEFAULT 1)""")
        conn.commit()

    def create(self, tool: str, args: dict[str, Any], first_run: datetime,
               every: timedelta | None = None) -> str:
        sid = f"sched_{uuid.uuid4().hex[:10]}"
        auth_id = self.gate.authorise("schedule", tool, args, reusable=True, source_ref=sid)
        with self.conn:
            self.conn.execute(
                "INSERT INTO schedules VALUES (?,?,?,?,?,?,1)",
                (sid, tool, json.dumps(args), auth_id, first_run.isoformat(),
                 int(every.total_seconds()) if every else None))
        return sid

    def cancel(self, sid: str) -> None:
        row = self.conn.execute("SELECT auth_id FROM schedules WHERE id=?", (sid,)).fetchone()
        with self.conn:
            self.conn.execute("UPDATE schedules SET active=0 WHERE id=?", (sid,))
        self.gate.revoke(row[0], reason="schedule cancelled")

    def run_due(self, now: datetime) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, tool, args_json, auth_id, next_run, interval_seconds FROM schedules "
            "WHERE active=1 AND next_run <= ?", (now.isoformat(),)).fetchall()
        ran = []
        for sid, tool, args_json, auth_id, next_run, interval in rows:
            try:
                result = self.gate.execute(tool, json.loads(args_json), auth_id=auth_id,
                                           thread_id=sid, now=now)
                ran.append({"schedule": sid, "result": result})
            except GateBlocked as e:
                ran.append({"schedule": sid, "blocked": str(e)})
            with self.conn:
                if interval:
                    nxt = datetime.fromisoformat(next_run) + timedelta(seconds=interval)
                    self.conn.execute("UPDATE schedules SET next_run=? WHERE id=?", (nxt.isoformat(), sid))
                else:
                    self.conn.execute("UPDATE schedules SET active=0 WHERE id=?", (sid,))
        return ran
