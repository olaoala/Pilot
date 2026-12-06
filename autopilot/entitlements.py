"""Plan entitlements, checked before work starts (Build Timeline v0.2, Phase 1).

Free plan: 1 goal, 3 standalone tasks (any mix of scheduled and repetitive),
5 active reminders, and on WhatsApp Business 35 replies a day plus 35
self-started (proactive) messages a month.

Pro and Max follow the draft in "Robin plans draft: Free, Pro and Max" (6 Dec 2026):
draft numbers for the pilot, to be tuned from real usage. Pro is the requirements
doc's Personal plan; Max is its Business plan. "paid" is kept, uncapped, for accounts
made before the tiers existed.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime


class LimitReached(Exception):
    pass


@dataclass(frozen=True)
class Plan:
    name: str
    goals: int | None
    tasks: int | None
    active_reminders: int | None
    whatsapp_replies_per_day: int | None
    whatsapp_proactive_per_month: int | None
    model: str
    # Monthly spend on model calls, in US dollars (provider billing currency).
    # Free is set at the pilot's ~$2 per user per month target; tune from pilot data.
    monthly_model_budget_usd: float | None
    rank: int = 0                      # free 0, pro 1, max 2: higher plans include lower ones


# Free AI cap lowered from $2.00 to $0.50 a month (agreed 6 Dec 2026) so free users stay cheap.
FREE = Plan("free", 1, 3, 5, 35, 35, "claude-haiku-5-5", monthly_model_budget_usd=0.50, rank=0)
PRO = Plan("pro", 5, 15, 50, 100, 150, "claude-sonnet-5-5", monthly_model_budget_usd=4.00, rank=1)
MAX = Plan("max", None, None, None, 300, 500, "claude-sonnet-5-5", monthly_model_budget_usd=10.00, rank=2)
PAID = Plan("paid", None, None, None, None, None, "claude-sonnet-5-5", monthly_model_budget_usd=None, rank=2)
PLANS = {p.name: p for p in (FREE, PRO, MAX, PAID)}

COUNTED = {"goal": "goals", "task": "tasks", "reminder": "active_reminders"}


class Entitlements:
    def __init__(self, conn: sqlite3.Connection, plan: Plan = FREE):
        self.conn, self.plan = conn, plan
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT,
            active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS whatsapp_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('reply', 'proactive')));
        """)
        conn.commit()

    def _count(self, kind: str) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) FROM items WHERE kind=? AND active=1", (kind,)).fetchone()[0]

    def add(self, kind: str, title: str) -> int:
        limit = getattr(self.plan, COUNTED[kind])
        if limit is not None and self._count(kind) >= limit:
            raise LimitReached(f"The {self.plan.name} plan allows {limit} active {COUNTED[kind].replace('_', ' ')}.")
        with self.conn:
            return self.conn.execute(
                "INSERT INTO items (kind, title) VALUES (?, ?)", (kind, title)).lastrowid

    def finish(self, item_id: int) -> None:
        with self.conn:
            self.conn.execute("UPDATE items SET active=0 WHERE id=?", (item_id,))

    def use_whatsapp(self, kind: str, now: datetime) -> None:
        if kind == "reply":
            limit, since = self.plan.whatsapp_replies_per_day, now.replace(hour=0, minute=0, second=0, microsecond=0)
            label = "replies today"
        else:
            limit, since = self.plan.whatsapp_proactive_per_month, now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            label = "self-started messages this month"
        if limit is not None:
            used = self.conn.execute(
                "SELECT COUNT(*) FROM whatsapp_usage WHERE kind=? AND at>=? AND at<=?",
                (kind, since.isoformat(), now.isoformat())).fetchone()[0]
            if used >= limit:
                raise LimitReached(f"WhatsApp limit reached: {limit} {label}.")
        with self.conn:
            self.conn.execute("INSERT INTO whatsapp_usage (at, kind) VALUES (?, ?)", (now.isoformat(), kind))
