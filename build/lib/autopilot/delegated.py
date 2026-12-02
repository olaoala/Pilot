"""Delegated task with review, as a LangGraph graph.

    draft -> review --approve--> execute -> END
               ^  |--edit-----> review   (user's edit needs one confirming yes)
               |  |--delay----> review   (waits again; remind_at recorded)
               |  |--reject---> END      (nothing sent)
               |  `--expire---> END      (deadline passed, nothing sent, user told)

`review` pauses with `interrupt()`. State lives in a SQLite checkpointer, so a
pending approval survives process restarts and can wait hours or days. Resume by
invoking the graph with `Command(resume={...})` on the same thread_id.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .gate import ApprovalGate, content_hash, utcnow

Status = Literal["drafted", "pending", "edited", "delayed", "approved", "done",
                 "rejected", "expired", "failed"]


class DelegatedState(TypedDict, total=False):
    request: dict[str, Any]
    tool: str
    args: dict[str, Any]
    deadline: str
    remind_at: str | None
    status: Status
    auth_id: str | None
    result: Any
    notices: list[str]


class DraftError(Exception):
    """The drafter could not produce a usable draft. Nothing is proposed."""


# A drafter turns the user's request into a proposed tool call. The prototype
# uses a deterministic template; the model gateway (Haiku / Sonnet) plugs in here.
Drafter = Callable[[dict[str, Any]], tuple[str, dict[str, Any]]]


def template_drafter(request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    return "send_email", {
        "to": list(request["to"]),
        "subject": request.get("subject", "Following up"),
        "body": f"Hello,\n\n{request['about']}\n\nBest regards,\n{request.get('sign_off', 'Ajoke')}",
    }


def _thread_id(config) -> str:
    return config["configurable"]["thread_id"]


def build_delegated_graph(gate: ApprovalGate, checkpointer, drafter: Drafter = template_drafter,
                          default_wait: timedelta = timedelta(days=2)):
    def draft(state: DelegatedState, config) -> Command:
        tid = _thread_id(config)
        try:
            tool, args = drafter(state["request"])
        except DraftError as e:
            gate.audit("draft_failed", thread_id=tid, reason=str(e))
            return Command(goto=END, update={"status": "failed", "notices": [
                f"I couldn't draft that, so nothing was proposed. {e}"]})
        deadline = state["request"].get("deadline") or (utcnow() + default_wait).isoformat()
        gate.audit("proposed", thread_id=tid, tool=tool, args=args, deadline=deadline)
        return Command(goto="review", update={
            "tool": tool, "args": args, "deadline": deadline, "status": "drafted",
            "auth_id": None, "remind_at": None, "notices": []})

    def review(state: DelegatedState, config) -> Command:
        tid = _thread_id(config)
        deadline = datetime.fromisoformat(state["deadline"])
        remind_at = datetime.fromisoformat(state["remind_at"]) if state.get("remind_at") else None
        # Idempotent: this node re-runs from the top on resume.
        gate.set_pending(tid, state["tool"], state["args"],
                         status="delayed" if state.get("status") == "delayed" else "pending",
                         deadline=deadline, remind_at=remind_at)

        decision: dict[str, Any] = interrupt({
            "question": "Send this?",
            "tool": state["tool"],
            "args": state["args"],
            "content_hash": content_hash(state["tool"], state["args"]),
            "deadline": state["deadline"],
            "choices": ["approve", "edit", "reject", "delay"],
        })

        action = decision.get("action")
        now = datetime.fromisoformat(decision["at"]) if decision.get("at") else utcnow()
        if action != "expire" and now > deadline:
            action = "expire"
        # The user must be answering the draft they were shown, not an older one.
        if action in ("approve", "edit") and decision.get("content_hash") not in (
                None, content_hash(state["tool"], state["args"])):
            gate.audit("stale_decision", thread_id=tid, decision=decision)
            return Command(goto="review")

        notices = list(state.get("notices", []))
        if action == "approve":
            auth_id = gate.authorise("approval", state["tool"], state["args"],
                                     expires_at=deadline, source_ref=tid, thread_id=tid)
            gate.set_pending(tid, state["tool"], state["args"], status="approved", deadline=deadline)
            return Command(goto="execute", update={"status": "approved", "auth_id": auth_id})

        if action == "edit":
            new_args = {**state["args"], **decision["args"]}
            gate.audit("edited", thread_id=tid, before=state["args"], after=new_args)
            return Command(goto="review", update={"args": new_args, "status": "edited"})

        if action == "delay":
            until = decision["until"]
            gate.audit("delayed", thread_id=tid, until=until)
            return Command(goto="review", update={"status": "delayed", "remind_at": until})

        if action == "reject":
            gate.audit("rejected", thread_id=tid, reason=decision.get("reason"))
            gate.set_pending(tid, state["tool"], state["args"], status="rejected", deadline=deadline)
            notices.append("Okay, I won't send it.")
            return Command(goto=END, update={"status": "rejected", "notices": notices})

        if action == "expire":
            gate.audit("expired", thread_id=tid, deadline=state["deadline"])
            gate.set_pending(tid, state["tool"], state["args"], status="expired", deadline=deadline)
            notices.append("No approval arrived before the deadline, so nothing was sent.")
            return Command(goto=END, update={"status": "expired", "notices": notices})

        gate.audit("unknown_decision", thread_id=tid, decision=decision)
        return Command(goto="review")

    def execute(state: DelegatedState, config) -> DelegatedState:
        tid = _thread_id(config)
        result = gate.execute(state["tool"], state["args"], auth_id=state["auth_id"], thread_id=tid)
        gate.set_pending(tid, state["tool"], state["args"], status="done")
        return {"status": "done", "result": result,
                "notices": [*state.get("notices", []), "Sent."]}

    g = StateGraph(DelegatedState)
    g.add_node("draft", draft, destinations=("review", END))
    g.add_node("review", review, destinations=("execute", "review", END))
    g.add_node("execute", execute)
    g.add_edge(START, "draft")
    g.add_edge("execute", END)
    return g.compile(checkpointer=checkpointer)
