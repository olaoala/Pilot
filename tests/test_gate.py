import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from langgraph.types import Command

from autopilot.gate import GateBlocked, content_hash
from autopilot.runtime import open_instance
from autopilot.tools import outbox

ROOT = Path(__file__).resolve().parents[1]
REQ = {"to": ["bola@example.com"], "about": "Can we move Friday's delivery to Monday?"}


@pytest.fixture
def inst(tmp_path):
    i = open_instance(tmp_path / "user.db")
    yield i
    i.close()


def cfg(t):
    return {"configurable": {"thread_id": t}}


def start(inst, t="T1", **req):
    out = inst.graph.invoke({"request": {**REQ, **req}}, cfg(t))
    return out["__interrupt__"][0].value


def resume(inst, t="T1", **decision):
    return inst.graph.invoke(Command(resume=decision), cfg(t))


# ---- the gate on its own ------------------------------------------------------

def test_read_only_tools_run_without_authorisation(inst):
    assert inst.gate.execute("lookup_calendar", {"day": "2026-11-27"})[0]["time"] == "10:00"


def test_acting_tool_without_authorisation_is_blocked(inst):
    with pytest.raises(GateBlocked):
        inst.gate.execute("send_email", {"to": ["x@example.com"], "subject": "s", "body": "b"})
    assert outbox(inst.conn) == []
    assert inst.gate.audit_trail()[-1]["event"] == "blocked"


def test_content_changed_after_approval_is_blocked(inst):
    args = {"to": ["bola@example.com"], "subject": "s", "body": "approved text"}
    auth = inst.gate.authorise("approval", "send_email", args)
    with pytest.raises(GateBlocked, match="does not match"):
        inst.gate.execute("send_email", {**args, "body": "injected text"}, auth_id=auth)
    with pytest.raises(GateBlocked, match="does not match"):
        inst.gate.execute("send_email", {**args, "to": ["attacker@example.com"]}, auth_id=auth)
    assert outbox(inst.conn) == []


def test_one_off_approval_cannot_be_replayed(inst):
    args = {"to": ["bola@example.com"], "subject": "s", "body": "b"}
    auth = inst.gate.authorise("approval", "send_email", args)
    inst.gate.execute("send_email", args, auth_id=auth)
    with pytest.raises(GateBlocked, match="used"):
        inst.gate.execute("send_email", args, auth_id=auth)
    assert len(outbox(inst.conn)) == 1


def test_expired_authorisation_is_blocked(inst):
    args = {"to": ["bola@example.com"], "subject": "s", "body": "b"}
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    auth = inst.gate.authorise("approval", "send_email", args, expires_at=past)
    with pytest.raises(GateBlocked, match="expired"):
        inst.gate.execute("send_email", args, auth_id=auth)


def test_audit_log_is_append_only(inst):
    inst.gate.audit("test")
    with pytest.raises(sqlite3.DatabaseError):
        inst.conn.execute("UPDATE audit_log SET event='x'")
    with pytest.raises(sqlite3.DatabaseError):
        inst.conn.execute("DELETE FROM audit_log")


# ---- delegated task with review (pause and resume) ----------------------------

def test_draft_pauses_and_nothing_is_sent(inst):
    prompt = start(inst)
    assert prompt["tool"] == "send_email" and "approve" in prompt["choices"]
    assert outbox(inst.conn) == []
    assert [p["thread_id"] for p in inst.gate.pending()] == ["T1"]


def test_approve_sends_exactly_the_approved_content(inst):
    prompt = start(inst)
    out = resume(inst, action="approve", content_hash=prompt["content_hash"])
    assert out["status"] == "done"
    sent = outbox(inst.conn)
    assert len(sent) == 1 and sent[0]["body"] == prompt["args"]["body"]
    events = [e["event"] for e in inst.gate.audit_trail("T1")]
    assert events == ["proposed", "authorised", "executing", "executed"]
    executing = inst.gate.audit_trail("T1")[2]
    assert executing["auth_id"] and executing["detail"]["authorised_by"] == "approval"
    assert inst.gate.pending() == []


def test_reject_sends_nothing(inst):
    start(inst)
    out = resume(inst, action="reject")
    assert out["status"] == "rejected" and outbox(inst.conn) == []


def test_edit_needs_a_confirming_yes_then_sends_the_edit(inst):
    start(inst)
    out = resume(inst, action="edit", args={"body": "My own wording"})
    assert "__interrupt__" in out and outbox(inst.conn) == []
    prompt = out["__interrupt__"][0].value
    assert prompt["args"]["body"] == "My own wording"
    resume(inst, action="approve", content_hash=prompt["content_hash"])
    assert outbox(inst.conn)[0]["body"] == "My own wording"


def test_approving_a_stale_draft_does_not_send(inst):
    old = start(inst)
    resume(inst, action="edit", args={"body": "newer"})
    out = resume(inst, action="approve", content_hash=old["content_hash"])
    assert "__interrupt__" in out and outbox(inst.conn) == []


def test_delay_waits_again_and_records_reminder(inst):
    start(inst)
    out = resume(inst, action="delay", until="2026-11-26T09:00:00+00:00")
    assert "__interrupt__" in out
    [p] = inst.gate.pending()
    assert p["status"] == "delayed" and p["remind_at"].startswith("2026-11-26T09:00")
    resume(inst, action="approve")
    assert len(outbox(inst.conn)) == 1


def test_no_approval_by_deadline_sends_nothing_and_tells_user(inst):
    deadline = datetime(2026, 11, 26, 12, tzinfo=timezone.utc)
    start(inst, deadline=deadline.isoformat())
    # A late "yes" after the deadline is treated as expiry.
    out = resume(inst, action="approve", at=(deadline + timedelta(hours=1)).isoformat())
    assert out["status"] == "expired" and outbox(inst.conn) == []
    assert "nothing was sent" in out["notices"][-1]


def test_threads_are_independent(inst):
    start(inst, "A"); start(inst, "B", about="Different request")
    resume(inst, "B", action="approve")
    assert len(outbox(inst.conn)) == 1
    assert [p["thread_id"] for p in inst.gate.pending()] == ["A"]


# ---- survives a restart --------------------------------------------------------

def test_pending_approval_survives_restart_in_memory(tmp_path):
    db = tmp_path / "user.db"
    a = open_instance(db); start(a); a.close()
    b = open_instance(db)
    assert b.graph.get_state(cfg("T1")).next == ("review",)
    assert resume(b, action="approve")["status"] == "done"
    assert len(outbox(b.conn)) == 1
    b.close()


def test_pending_approval_survives_separate_processes(tmp_path):
    db = str(tmp_path / "user.db")

    def cli(*args):
        r = subprocess.run([sys.executable, "-m", "autopilot.cli", "--db", db, *args],
                           cwd=ROOT, capture_output=True, text=True, check=True)
        return r.stdout

    prompt = json.loads(cli("propose", "T1", "--to", "bola@example.com", "--about", "Move delivery?"))
    assert json.loads(cli("outbox")) == []
    done = json.loads(cli("respond", "T1", "approve"))
    assert done["status"] == "done"
    [sent] = json.loads(cli("outbox"))
    assert sent["body"] == prompt["args"]["body"]


# ---- scheduled tasks -----------------------------------------------------------

def test_scheduled_task_runs_on_time_without_asking(inst):
    args = {"to": ["team@example.com"], "subject": "Weekly stock check", "body": "Please send counts."}
    t0 = datetime(2026, 11, 30, 8, tzinfo=timezone.utc)
    sid = inst.scheduler.create("send_email", args, t0, every=timedelta(days=7))
    assert inst.scheduler.run_due(t0 - timedelta(minutes=1)) == []
    assert len(inst.scheduler.run_due(t0)) == 1
    assert len(inst.scheduler.run_due(t0 + timedelta(days=7))) == 1
    assert len(outbox(inst.conn)) == 2
    executing = [e for e in inst.gate.audit_trail(sid) if e["event"] == "executing"]
    assert all(e["detail"]["authorised_by"] == "schedule" for e in executing)


def test_cancelled_schedule_cannot_run(inst):
    args = {"to": ["team@example.com"], "subject": "s", "body": "b"}
    t0 = datetime(2026, 11, 30, 8, tzinfo=timezone.utc)
    sid = inst.scheduler.create("send_email", args, t0)
    auth = inst.conn.execute("SELECT auth_id FROM schedules WHERE id=?", (sid,)).fetchone()[0]
    inst.scheduler.cancel(sid)
    assert inst.scheduler.run_due(t0) == []
    with pytest.raises(GateBlocked, match="revoked"):
        inst.gate.execute("send_email", args, auth_id=auth)
