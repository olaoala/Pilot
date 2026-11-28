"""Model gateway: every Claude call goes through here so it can be capped and costed.

Before a call, the user's spend this month is checked against their plan's model
budget. After it, the tokens from `response.usage` and their dollar cost are
recorded per user. Costs are kept in US dollars because that is how the model
provider bills; subscriptions are priced in naira separately.

The gateway has the same `messages.parse(...)` / `messages.create(...)` shape as
the Anthropic client, so callers such as ClaudeDrafter take either one.

Caps are checked before a call, so the call that crosses the line still
completes; the next one is refused. One draft costs a fraction of a cent, so the
overshoot is tiny.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Callable

from .entitlements import LimitReached, Plan
from .gate import utcnow


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Configuration: check against the live price list."""
    input: float
    output: float
    cache_read: float
    cache_write: float


# From Anthropic's published prices (Nov 2026). Cache prices for Haiku are estimated
# as 0.1x (read) and 1.25x (write) of input, the usual ratios. Haiku 5.5 input above
# 100K tokens costs more ($0.50 / $2.50); drafts are far below that.
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10, cache_write=2.50),
}


def cost_usd(model: str, usage: Any) -> float:
    p = PRICES[model]
    get = lambda name: getattr(usage, name, 0) or 0  # noqa: E731
    return (get("input_tokens") * p.input + get("output_tokens") * p.output
            + get("cache_read_input_tokens") * p.cache_read
            + get("cache_creation_input_tokens") * p.cache_write) / 1_000_000


class ModelGateway:
    def __init__(self, conn: sqlite3.Connection, plan: Plan, client: Any = None,
                 clock: Callable[[], datetime] = utcnow):
        import anthropic  # imported here so tests with a stand-in client need no key
        self.conn, self.plan, self.clock = conn, plan, clock
        self.client = client or anthropic.Anthropic()
        conn.execute("""CREATE TABLE IF NOT EXISTS model_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, model TEXT NOT NULL,
            purpose TEXT, input_tokens INTEGER, output_tokens INTEGER,
            cache_read_tokens INTEGER, cache_write_tokens INTEGER, cost_usd REAL NOT NULL)""")
        conn.commit()
        self.messages = SimpleNamespace(parse=self._call("parse"), create=self._call("create"))

    def spent_this_month(self, now: datetime | None = None) -> float:
        now = now or self.clock()
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return self.conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM model_usage WHERE at >= ?",
            (start.isoformat(),)).fetchone()[0]

    def usage_report(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or self.clock()
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        rows = self.conn.execute(
            """SELECT model, COUNT(*), SUM(input_tokens), SUM(output_tokens), SUM(cost_usd)
               FROM model_usage WHERE at >= ? GROUP BY model""", (start.isoformat(),)).fetchall()
        return {"month": start.strftime("%Y-%m"), "budget_usd": self.plan.monthly_model_budget_usd,
                "spent_usd": round(sum(r[4] for r in rows), 6),
                "by_model": {r[0]: {"calls": r[1], "input_tokens": r[2], "output_tokens": r[3],
                                    "cost_usd": round(r[4], 6)} for r in rows}}

    def _call(self, method: str):
        def call(*, model: str | None = None, purpose: str = "", **kwargs):
            model = model or self.plan.model
            if model not in PRICES:
                raise ValueError(f"no price configured for {model!r}")
            now = self.clock()
            budget = self.plan.monthly_model_budget_usd
            if budget is not None and self.spent_this_month(now) >= budget:
                raise LimitReached(
                    f"This month's AI allowance on the {self.plan.name} plan is used up.")
            response = getattr(self.client.messages, method)(model=model, **kwargs)
            u = response.usage
            with self.conn:
                self.conn.execute(
                    """INSERT INTO model_usage (at, model, purpose, input_tokens, output_tokens,
                       cache_read_tokens, cache_write_tokens, cost_usd) VALUES (?,?,?,?,?,?,?,?)""",
                    (now.isoformat(), model, purpose, getattr(u, "input_tokens", 0),
                     getattr(u, "output_tokens", 0), getattr(u, "cache_read_input_tokens", 0) or 0,
                     getattr(u, "cache_creation_input_tokens", 0) or 0, cost_usd(model, u)))
            return response
        return call
