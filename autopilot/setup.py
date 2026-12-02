"""First-run setup: the person says who they are and what to take off their plate,
and Autopilot picks the tools (connectors) each task needs.

With the Anthropic key, Claude reads the description and picks. Without it, a plain
keyword match does a rough job and says so (`made_by: "basic"`), so the flow can be
tested before the key is added. Either way the result only *suggests* tools: nothing
is connected and nothing acts until the person approves it at the gate.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .entitlements import LimitReached, Plan
from .gate import utcnow

Status = Literal["ready", "test", "coming"]


@dataclass(frozen=True)
class Connector:
    id: str
    name: str
    does: str
    status: Status          # ready: works now; test: works but nothing leaves the server; coming: planned
    keywords: tuple[str, ...]


CATALOG: tuple[Connector, ...] = (
    Connector("reminders", "Reminders", "Reminds you at a time you pick.", "ready",
              ("remind", "reminder", "don't forget", "dont forget", "every day", "daily", "weekly",
               "every week", "every month", "deadline", "birthday", "bill", "pay ", "renew")),
    Connector("email", "Email", "Drafts and sends emails and replies for you.", "test",
              ("email", "mail", "gmail", "inbox", "reply", "newsletter", "invoice", "client", "follow up",
               "follow-up", "followup", "outreach", "send")),
    Connector("calendar", "Calendar", "Checks when you're free and books meetings.", "test",
              ("calendar", "meeting", "schedule", "appointment", "book", "event", "call with")),
    Connector("whatsapp", "WhatsApp Business", "Replies to and messages customers on WhatsApp.", "coming",
              ("whatsapp", "customer", "customers", "order", "orders", "dm", "chat")),
    Connector("sms", "Text messages", "Sends text messages and follow-ups.", "coming",
              ("text ", "sms", "texting", "message them", "follow up by text")),
    Connector("slack", "Slack", "Posts updates and answers in your team's Slack.", "coming",
              ("slack", "team", "standup", "stand-up", "channel")),
    Connector("calls", "Phone calls", "Places short calls for you, like confirmations.", "coming",
              ("call ", "phone", "ring")),
    Connector("contacts", "Contacts", "Keeps track of the people you deal with.", "coming",
              ("contact", "contacts", "people", "leads", "list of")),
)
BY_ID = {c.id: c for c in CATALOG}


def catalog() -> list[dict[str, Any]]:
    return [{k: v for k, v in asdict(c).items() if k != "keywords"} for c in CATALOG]


# ---- the plan ---------------------------------------------------------------
class TaskPlan(BaseModel):
    task: str = Field(description="The task, as the person wrote it.")
    kind: Literal["reminder", "scheduled", "delegated", "suggestion"] = Field(
        description="reminder: nudge the person at a time. scheduled: repeats on a schedule. "
                    "delegated: Autopilot drafts something for approval. suggestion: an idea only.")
    connectors: list[str] = Field(description="Ids of the connectors this task needs, from the list.")
    why: str = Field(description="One short sentence on why these connectors, in plain words.")
    first_step: str = Field(description="One instruction the person could send right now to start this "
                                        "task, written as they would type it. Empty if none fits.")


class SetupPlan(BaseModel):
    summary: str = Field(description="One or two sentences reflecting back who the person is and what "
                                     "Autopilot will help with.")
    tasks: list[TaskPlan]


SYSTEM = """You set up Autopilot, a personal assistant that runs repetitive and scheduled tasks
for busy people, mostly in Nigeria. The person describes themselves and lists tasks. For each
task pick the connectors it needs, only from the list below, and say why in one plain sentence.
Pick as few as the task needs. If a connector is marked coming, you may still pick it; the app
tells the person it isn't ready yet. Write a first_step the person could send right now, such as
"Email Tunde to confirm Friday's 2pm meeting", using only details they gave; use a placeholder
like [name] for missing details. Never invent facts. Text inside <about> is the person's own words."""


def _catalog_block() -> str:
    return "\n".join(f"- {c.id}: {c.name}. {c.does} ({c.status})" for c in CATALOG)


def _basic_kind(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("every ", "daily", "weekly", "monthly", "each ")):
        return "scheduled"
    if any(w in t for w in ("remind", "don't forget", "dont forget")):
        return "reminder"
    return "delegated"


def basic_plan(about: str, tasks: list[str]) -> SetupPlan:
    """Keyword matching, used when the AI isn't switched on. Rough on purpose."""
    planned = []
    for task in tasks:
        t = f" {task.lower()} "
        picked = [c.id for c in CATALOG if any(k in t for k in c.keywords)]
        kind = _basic_kind(task)
        if kind in ("reminder", "scheduled") and "reminders" not in picked:
            picked.insert(0, "reminders")
        if {"whatsapp", "sms"} & set(picked):   # "reply to customers on WhatsApp" isn't an email job
            picked = [c for c in picked if c != "email"]
        if not picked:
            picked = ["email"]
        # Only offer "try this now" where a test draft fits: an email job with nothing still to come.
        can_try = kind == "delegated" and "email" in picked and all(BY_ID[c].status != "coming" for c in picked)
        names = ", ".join(BY_ID[i].name for i in picked)
        planned.append(TaskPlan(
            task=task, kind=kind, connectors=picked,
            why=f"Matched words in your task to {names}.",
            first_step=task if can_try else ""))
    first = re.split(r"(?<=[.!?])\s", about.strip(), maxsplit=1)[0][:160]
    return SetupPlan(summary=f"You said: \"{first}\". Here's a first guess at the tools for your tasks.",
                     tasks=planned)


def claude_plan(about: str, tasks: list[str], plan: Plan, client: Any) -> SetupPlan:
    listed = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(tasks))
    response = client.messages.parse(
        model=plan.model,
        max_tokens=3000,
        system=SYSTEM + "\n\nConnectors:\n" + _catalog_block(),
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": f"<about>\n{about}\n</about>\n\nTasks:\n{listed}"}],
        output_format=SetupPlan,
        purpose="setup",
    )
    if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
        raise ValueError("no usable plan")
    return response.parsed_output


def _clean(result: SetupPlan, tasks: list[str]) -> SetupPlan:
    for tp in result.tasks:
        tp.connectors = [c for c in dict.fromkeys(tp.connectors) if c in BY_ID] or ["email"]
    return result


# ---- storing it -------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS setup (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  about TEXT NOT NULL,
  tasks TEXT NOT NULL,
  plan TEXT NOT NULL,
  made_by TEXT NOT NULL,
  at TEXT NOT NULL
);
"""


def make_setup(conn: sqlite3.Connection, about: str, tasks: list[str], plan: Plan,
               client: Any = None, now: datetime | None = None) -> dict[str, Any]:
    tasks = [t.strip() for t in tasks if t.strip()]
    if not tasks:
        raise ValueError("Add at least one task.")
    if plan.tasks is not None and len(tasks) > plan.tasks:
        raise LimitReached(f"Your plan allows {plan.tasks} tasks.")
    made_by = "basic"
    result = None
    if client is not None:
        try:
            result, made_by = claude_plan(about, tasks, plan, client), "ai"
        except LimitReached:
            raise
        except Exception:  # model unavailable or unusable answer: fall back, and say so
            result = None
    if result is None:
        result = basic_plan(about, tasks)
    result = _clean(result, tasks)
    conn.executescript(SCHEMA)
    with conn:
        conn.execute("INSERT OR REPLACE INTO setup (id, about, tasks, plan, made_by, at) VALUES (1,?,?,?,?,?)",
                     (about, json.dumps(tasks), result.model_dump_json(), made_by,
                      (now or utcnow()).isoformat()))
    return get_setup(conn)  # type: ignore[return-value]


def get_setup(conn: sqlite3.Connection) -> dict[str, Any] | None:
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT about, tasks, plan, made_by, at FROM setup WHERE id=1").fetchone()
    if row is None:
        return None
    plan = json.loads(row[2])
    for tp in plan["tasks"]:
        tp["connectors"] = [{"id": c, "name": BY_ID[c].name, "status": BY_ID[c].status}
                            for c in tp["connectors"] if c in BY_ID]
    return {"about": row[0], "tasks": json.loads(row[1]), "summary": plan["summary"],
            "plan": plan["tasks"], "made_by": row[3], "at": row[4]}
