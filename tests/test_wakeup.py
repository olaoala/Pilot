from datetime import datetime, timedelta, timezone

import pytest
from langgraph.types import Command

from autopilot.runtime import open_instance
from autopilot.tools import outbox
from autopilot.wakeup import add_reminder, notifications, tick

T0 = datetime(2026, 11, 30, 8, tzinfo=timezone.utc)


@pytest.fixture
def inst(tmp_path):
    i = open_instance(tmp_path / "u.db")
    yield i
    i.close()


def start(inst, tid, **req):
    req = {"to": ["bola@example.com"], "about": "Move delivery?", **req}
    return inst.graph.invoke({"request": req}, {"configurable": {"thread_id": tid}})


def test_reminder_fires_on_time_and_only_once(inst):
    rid = add_reminder(inst, "Call the supplier", T0)
    assert tick(inst, T0 - timedelta(seconds=1))["reminders"] == []
    assert tick(inst, T0)["reminders"] == [rid]
    assert tick(inst, T0 + timedelta(minutes=5))["reminders"] == []
    [n] = notifications(inst.conn)
    assert n["kind"] == "reminder" and n["text"] == "Call the supplier"
    assert n["choices"] == ["do it now", "later", "done", "skip"]


def test_missed_deadline_expires_and_nothing_is_sent(inst):
    start(inst, "T1", deadline=T0.isoformat())
    assert tick(inst, T0 - timedelta(minutes=1))["expired"] == []
    assert tick(inst, T0)["expired"] == ["T1"]
    assert outbox(inst.conn) == [] and inst.gate.pending() == []
    assert inst.graph.get_state({"configurable": {"thread_id": "T1"}}).values["status"] == "expired"
    assert "nothing was sent" in notifications(inst.conn)[-1]["text"]


def test_delayed_approval_is_nudged_at_remind_time_then_can_be_approved(inst):
    cfg = {"configurable": {"thread_id": "T2"}}
    # The deadline must be in the real future: sending checks the approval against the real clock.
    start(inst, "T2", deadline=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat())
    inst.graph.invoke(Command(resume={"action": "delay", "until": T0.isoformat(),
                                      "at": (T0 - timedelta(hours=1)).isoformat()}), cfg)
    assert tick(inst, T0 - timedelta(minutes=1))["nudged"] == []
    assert tick(inst, T0)["nudged"] == ["T2"]
    assert tick(inst, T0 + timedelta(minutes=1))["nudged"] == []   # nudged once
    assert notifications(inst.conn)[-1]["kind"] == "approval_nudge"
    out = inst.graph.invoke(Command(resume={"action": "approve", "at": T0.isoformat()}), cfg)
    assert out["status"] == "done" and len(outbox(inst.conn)) == 1


def test_tick_runs_due_scheduled_tasks(inst):
    args = {"to": ["team@example.com"], "subject": "Stock check", "body": "Counts please."}
    inst.scheduler.create("send_email", args, T0)
    assert len(tick(inst, T0)["scheduled"]) == 1
    assert len(outbox(inst.conn)) == 1
