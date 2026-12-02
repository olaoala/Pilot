"""The scheduler wake-up: one `tick(now)` does everything that is due.

- Reminders fire at their due time with a do it now / later / done / skip prompt.
  Reminders involve no acting tool, so they don't pass the gate.
- Delayed approvals are re-sent to the user when their remind-at time comes.
- Approvals still pending after their deadline are expired: the paused graph is
  resumed with "expire", so nothing is sent and the user is told.
- Scheduled tasks that are due run through the gate (see scheduled.py).

Notifications go to a local table for now; the push and WhatsApp services read
from it later. Every tick is safe to repeat: work done once is marked done.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from langgraph.types import Command

from .runtime import Instance


def _setup(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled', fired_at TEXT);
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL,
        ref TEXT, payload TEXT NOT NULL);
    """)
    conn.commit()


def notify(conn: sqlite3.Connection, now: datetime, kind: str, ref: str | None, **payload: Any) -> None:
    with conn:
        conn.execute("INSERT INTO notifications (at, kind, ref, payload) VALUES (?,?,?,?)",
                     (now.isoformat(), kind, ref, json.dumps(payload, default=str)))


def notifications(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    _setup(conn)
    rows = conn.execute("SELECT id, at, kind, ref, payload FROM notifications ORDER BY id").fetchall()
    return [{"id": r[0], "at": r[1], "kind": r[2], "ref": r[3], **json.loads(r[4])} for r in rows]


def add_reminder(inst: Instance, text: str, due_at: datetime) -> int:
    _setup(inst.conn)
    with inst.conn:
        rid = inst.conn.execute("INSERT INTO reminders (text, due_at) VALUES (?, ?)",
                                (text, due_at.isoformat())).lastrowid
    inst.gate.audit("reminder_created", thread_id=f"reminder_{rid}", text=text, due_at=due_at)
    return rid


def tick(inst: Instance, now: datetime) -> dict[str, list]:
    conn, gate = inst.conn, inst.gate
    _setup(conn)
    done: dict[str, list] = {"reminders": [], "nudged": [], "expired": [], "scheduled": []}

    # 1. Reminders
    for rid, text in conn.execute(
            "SELECT id, text FROM reminders WHERE status='scheduled' AND due_at <= ? ORDER BY due_at",
            (now.isoformat(),)).fetchall():
        with conn:
            conn.execute("UPDATE reminders SET status='fired', fired_at=? WHERE id=?", (now.isoformat(), rid))
        notify(conn, now, "reminder", f"reminder_{rid}", text=text,
               choices=["do it now", "later", "done", "skip"])
        gate.audit("reminder_fired", thread_id=f"reminder_{rid}")
        done["reminders"].append(rid)

    # 2 and 3. Pending approvals: expire past the deadline, otherwise nudge delayed ones.
    for p in gate.pending():
        tid = p["thread_id"]
        cfg = {"configurable": {"thread_id": tid}}
        if p["deadline"] and datetime.fromisoformat(p["deadline"]) <= now:
            out = inst.graph.invoke(Command(resume={"action": "expire", "at": now.isoformat()}), cfg)
            notify(conn, now, "expired", tid, text=out.get("notices", [""])[-1])
            done["expired"].append(tid)
        elif p["status"] == "delayed" and p["remind_at"] and datetime.fromisoformat(p["remind_at"]) <= now:
            # Re-ask once; the draft goes back to plain pending until the user answers.
            gate.set_pending(tid, p["tool"], p["args"], status="pending",
                             deadline=datetime.fromisoformat(p["deadline"]) if p["deadline"] else None)
            notify(conn, now, "approval_nudge", tid, tool=p["tool"], args=p["args"],
                   choices=["approve", "edit", "reject", "delay"])
            gate.audit("nudged", thread_id=tid)
            done["nudged"].append(tid)

    # 4. Scheduled tasks
    done["scheduled"] = inst.scheduler.run_due(now)
    return done
