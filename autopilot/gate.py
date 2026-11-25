"""The approval gate.

Acting tools never run unless the gate finds a matching authorisation. An
authorisation is bound to one tool and the exact content of its arguments (by
hash), so content changed after approval no longer matches and is blocked.
The gate, not the model, enforces this. Every proposal, decision and execution
is written to an append-only audit log.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def content_hash(tool: str, args: dict[str, Any]) -> str:
    blob = json.dumps({"tool": tool, "args": args}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


class GateBlocked(Exception):
    """Raised when an acting tool is called without matching authorisation."""


@dataclass(frozen=True)
class Tool:
    name: str
    read_only: bool
    fn: Callable[..., Any]


SCHEMA = """
CREATE TABLE IF NOT EXISTS authorisations (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('approval', 'instruction', 'schedule')),
    tool TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    args_json TEXT NOT NULL,
    reusable INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'used', 'revoked')),
    expires_at TEXT,
    source_ref TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_approvals (
    thread_id TEXT PRIMARY KEY,
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    deadline TEXT,
    remind_at TEXT,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    event TEXT NOT NULL,
    thread_id TEXT,
    auth_id TEXT,
    detail_json TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""


class ApprovalGate:
    def __init__(self, conn: sqlite3.Connection, tools: list[Tool]):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.tools = {t.name: t for t in tools}

    # ---- audit -------------------------------------------------------------
    def audit(self, event: str, *, thread_id: str | None = None,
              auth_id: str | None = None, **detail: Any) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO audit_log (at, event, thread_id, auth_id, detail_json) VALUES (?,?,?,?,?)",
                (utcnow().isoformat(), event, thread_id, auth_id, json.dumps(detail, default=str)),
            )

    def audit_trail(self, thread_id: str | None = None) -> list[dict[str, Any]]:
        q = "SELECT * FROM audit_log" + (" WHERE thread_id = ?" if thread_id else "") + " ORDER BY seq"
        rows = self.conn.execute(q, (thread_id,) if thread_id else ()).fetchall()
        return [dict(r) | {"detail": json.loads(r["detail_json"])} for r in rows]

    # ---- pending approvals (what the app shows as yes / no / delay prompts) -
    def set_pending(self, thread_id: str, tool: str, args: dict, *, status: str,
                    deadline: datetime | None = None, remind_at: datetime | None = None) -> None:
        with self.conn:
            self.conn.execute(
                """INSERT INTO pending_approvals
                   (thread_id, tool, args_json, content_hash, deadline, remind_at, status, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(thread_id) DO UPDATE SET tool=excluded.tool, args_json=excluded.args_json,
                     content_hash=excluded.content_hash, deadline=excluded.deadline,
                     remind_at=excluded.remind_at, status=excluded.status, updated_at=excluded.updated_at""",
                (thread_id, tool, json.dumps(args, sort_keys=True), content_hash(tool, args),
                 deadline.isoformat() if deadline else None,
                 remind_at.isoformat() if remind_at else None, status, utcnow().isoformat()),
            )

    def pending(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM pending_approvals WHERE status IN ('pending', 'delayed') ORDER BY updated_at"
        ).fetchall()
        return [dict(r) | {"args": json.loads(r["args_json"])} for r in rows]

    # ---- authorisations ----------------------------------------------------
    def authorise(self, kind: str, tool: str, args: dict[str, Any], *, reusable: bool = False,
                  expires_at: datetime | None = None, source_ref: str | None = None,
                  thread_id: str | None = None) -> str:
        if tool not in self.tools or self.tools[tool].read_only:
            raise ValueError(f"{tool!r} is not a known acting tool")
        auth_id = f"auth_{uuid.uuid4().hex[:12]}"
        with self.conn:
            self.conn.execute(
                """INSERT INTO authorisations
                   (id, kind, tool, content_hash, args_json, reusable, expires_at, source_ref, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (auth_id, kind, tool, content_hash(tool, args), json.dumps(args, sort_keys=True),
                 int(reusable), expires_at.isoformat() if expires_at else None, source_ref,
                 utcnow().isoformat()),
            )
        self.audit("authorised", thread_id=thread_id, auth_id=auth_id, kind=kind, tool=tool,
                   args=args, source_ref=source_ref)
        return auth_id

    def revoke(self, auth_id: str, *, reason: str = "") -> None:
        with self.conn:
            self.conn.execute("UPDATE authorisations SET status='revoked' WHERE id=?", (auth_id,))
        self.audit("revoked", auth_id=auth_id, reason=reason)

    # ---- the gate itself ---------------------------------------------------
    def execute(self, tool_name: str, args: dict[str, Any], *, auth_id: str | None = None,
                thread_id: str | None = None, now: datetime | None = None) -> Any:
        tool = self.tools.get(tool_name)
        if tool is None:
            raise GateBlocked(f"unknown tool {tool_name!r}")
        if tool.read_only:
            self.audit("read", thread_id=thread_id, tool=tool_name, args=args)
            return tool.fn(**args)

        now = now or utcnow()

        def block(reason: str) -> GateBlocked:
            self.audit("blocked", thread_id=thread_id, auth_id=auth_id, tool=tool_name,
                       args=args, reason=reason)
            return GateBlocked(reason)

        if auth_id is None:
            raise block("acting tool called without authorisation")
        row = self.conn.execute("SELECT * FROM authorisations WHERE id=?", (auth_id,)).fetchone()
        if row is None:
            raise block("authorisation not found")
        if row["tool"] != tool_name or row["content_hash"] != content_hash(tool_name, args):
            raise block("content does not match what was authorised")
        if row["status"] != "active":
            raise block(f"authorisation is {row['status']}")
        if row["expires_at"] and now > datetime.fromisoformat(row["expires_at"]):
            raise block("authorisation has expired")
        if not row["reusable"]:
            # Consume atomically so a one-off approval can never be replayed.
            with self.conn:
                cur = self.conn.execute(
                    "UPDATE authorisations SET status='used' WHERE id=? AND status='active'", (auth_id,))
            if cur.rowcount != 1:
                raise block("authorisation already used")

        self.audit("executing", thread_id=thread_id, auth_id=auth_id, tool=tool_name,
                   args=args, authorised_by=row["kind"], source_ref=row["source_ref"])
        result = tool.fn(**args)
        self.audit("executed", thread_id=thread_id, auth_id=auth_id, tool=tool_name, result=result)
        return result
