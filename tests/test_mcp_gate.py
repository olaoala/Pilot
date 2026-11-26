"""The gate stops a vendor MCP write until the user approves it."""
import json
import sys
from pathlib import Path

import pytest
from langgraph.types import Command
from mcp import StdioServerParameters

from autopilot.delegated import build_delegated_graph
from autopilot.gate import GateBlocked
from autopilot.mcp_tools import McpServerSpec, load_mcp_tools
from autopilot.runtime import open_instance

SERVER = Path(__file__).parent / "fixtures" / "fake_tracker_server.py"


@pytest.fixture
def tracker(tmp_path):
    store = tmp_path / "issues.json"
    spec = McpServerSpec(
        name="tracker",
        params=StdioServerParameters(command=sys.executable, args=[str(SERVER)],
                                     env={"TRACKER_FILE": str(store)}),
        marks={"list_issues": "read", "create_issue": "acting"},  # delete_issue unlisted
    )
    return spec, store


def issues(store):
    return json.loads(store.read_text()) if store.exists() else []


def test_registry_marks_decide_not_vendor_hints(tracker):
    spec, _ = tracker
    marks = {t.name: t.read_only for t in load_mcp_tools(spec)}
    assert marks == {"tracker.list_issues": True, "tracker.create_issue": False,
                     # vendor hints read-only, but our registry doesn't list it: acting
                     "tracker.delete_issue": False}


def test_mcp_read_runs_without_approval(tracker, tmp_path):
    spec, _ = tracker
    inst = open_instance(tmp_path / "u.db", load_mcp_tools(spec))
    assert inst.gate.execute("tracker.list_issues", {}) == []
    inst.close()


def test_mcp_write_blocked_without_approval(tracker, tmp_path):
    spec, store = tracker
    inst = open_instance(tmp_path / "u.db", load_mcp_tools(spec))
    with pytest.raises(GateBlocked):
        inst.gate.execute("tracker.create_issue", {"title": "Reorder rice"})
    with pytest.raises(GateBlocked):
        inst.gate.execute("tracker.delete_issue", {"issue_id": 1})
    assert issues(store) == []
    inst.close()


def test_mcp_write_waits_at_gate_then_runs_on_approval(tracker, tmp_path):
    spec, store = tracker
    db = tmp_path / "u.db"

    def drafter(req):
        return "tracker.create_issue", {"title": req["title"], "description": req["detail"]}

    inst = open_instance(db, load_mcp_tools(spec))
    graph = build_delegated_graph(inst.gate, inst.graph.checkpointer, drafter=drafter)
    cfg = {"configurable": {"thread_id": "M1"}}

    out = graph.invoke({"request": {"title": "Reorder rice", "detail": "Stock below 5 bags"}}, cfg)
    prompt = out["__interrupt__"][0].value
    assert prompt["tool"] == "tracker.create_issue"
    assert issues(store) == []                       # paused: nothing written yet

    out = graph.invoke(Command(resume={"action": "approve",
                                       "content_hash": prompt["content_hash"]}), cfg)
    assert out["status"] == "done"
    assert issues(store) == [{"id": 1, "title": "Reorder rice", "description": "Stock below 5 bags"}]
    events = [e["event"] for e in inst.gate.audit_trail("M1")]
    assert events == ["proposed", "authorised", "executing", "executed"]
    inst.close()


def test_rejected_mcp_write_never_reaches_vendor(tracker, tmp_path):
    spec, store = tracker
    inst = open_instance(tmp_path / "u.db", load_mcp_tools(spec))
    graph = build_delegated_graph(inst.gate, inst.graph.checkpointer,
                                  drafter=lambda r: ("tracker.create_issue", {"title": "x"}))
    cfg = {"configurable": {"thread_id": "M2"}}
    graph.invoke({"request": {}}, cfg)
    assert graph.invoke(Command(resume={"action": "reject"}), cfg)["status"] == "rejected"
    assert issues(store) == []
    inst.close()
