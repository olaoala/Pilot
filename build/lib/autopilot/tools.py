"""Stand-in tools for the prototype. Test data only: nothing leaves the machine.

`send_email` writes to a local outbox table instead of sending, so tests and the
demo can see exactly what would have gone out.
"""
from __future__ import annotations

import json
import sqlite3

from .gate import Tool, utcnow


def make_tools(conn: sqlite3.Connection) -> list[Tool]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, tool TEXT, payload TEXT)"
    )
    conn.commit()

    def send_email(to: list[str], subject: str, body: str) -> dict:
        with conn:
            cur = conn.execute(
                "INSERT INTO outbox (at, tool, payload) VALUES (?,?,?)",
                (utcnow().isoformat(), "send_email",
                 json.dumps({"to": to, "subject": subject, "body": body})),
            )
        return {"sent": True, "outbox_id": cur.lastrowid}

    def lookup_calendar(day: str) -> list[dict]:
        return [{"day": day, "time": "10:00", "title": "Supplier call (test data)"}]

    return [
        Tool("send_email", read_only=False, fn=send_email),
        Tool("lookup_calendar", read_only=True, fn=lookup_calendar),
    ]


def outbox(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, at, tool, payload FROM outbox ORDER BY id").fetchall()
    return [{"id": r[0], "at": r[1], "tool": r[2], **json.loads(r[3])} for r in rows]
