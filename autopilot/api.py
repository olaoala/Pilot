"""Web API for the mobile app.

Every endpoint except sign-in needs `Authorization: Bearer <session token>`. The
token decides which user's instance is opened, so a request can only ever reach
that one user's data.

    Sign-in       POST /auth/phone/start, /auth/phone/verify, /auth/google, /auth/sign-out
                  POST /auth/link/phone, /auth/link/google   (add a second sign-in)
    Account       GET  /me, GET /usage
    Requests      POST /requests                -> Claude drafts, then it waits for you
    Approvals     GET  /approvals, POST /approvals/{id}   (approve, edit, reject, delay)
    Reminders     GET  /reminders, POST /reminders
    Notifications GET  /notifications?after=<id>   (polling until push exists)

Run locally:  uvicorn autopilot.api:app --reload   (needs the env settings in README)
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field

from .auth import Accounts, AuthError
from .delegated import Drafter, build_delegated_graph
from .entitlements import PLANS, Plan
from .gate import utcnow
from .runtime import Instance, open_instance
from .wakeup import add_reminder, notifications

Clock = Callable[[], datetime]
DrafterFactory = Callable[[Plan, Instance], Drafter]


def _drafting_not_ready(request: dict[str, Any]):
    from .delegated import DraftError
    raise DraftError("Drafting isn't switched on yet. Please try again later.")


def claude_drafter_factory(plan: Plan, inst: Instance) -> Drafter:
    import os
    if not os.environ.get("ANTHROPIC_API_KEY"):
        # No Claude key yet: everything else works, and requests say drafting isn't ready.
        return _drafting_not_ready
    from .claude_drafter import EMAIL_TOOL, ClaudeDrafter
    from .gateway import ModelGateway
    return ClaudeDrafter(plan, [EMAIL_TOOL], ModelGateway(inst.conn, plan))


# ---- request bodies ------------------------------------------------------
class PhoneStart(BaseModel):
    phone: str


class PhoneVerify(BaseModel):
    phone: str
    code: str = Field(min_length=6, max_length=6)


class GoogleSignIn(BaseModel):
    id_token: str


class NewRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)
    context: str | None = Field(default=None, max_length=20000,
                                description="Outside text, e.g. a message being replied to. Treated as untrusted.")
    deadline: datetime | None = None


class Decision(BaseModel):
    action: Literal["approve", "edit", "reject", "delay"]
    content_hash: str | None = Field(default=None, description="Hash of the draft the user saw; required to approve.")
    args: dict[str, Any] | None = Field(default=None, description="For edit: the fields the user changed.")
    until: datetime | None = Field(default=None, description="For delay: when to ask again.")


class NewReminder(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    due_at: datetime


def create_app(accounts: Accounts, *, drafter_factory: DrafterFactory = claude_drafter_factory,
               clock: Clock = utcnow) -> FastAPI:
    app = FastAPI(title="Autopilot API", version="0.1.0")

    def fail(e: AuthError, status: int = 400):
        raise HTTPException(status, str(e))

    # ---- who is calling ----------------------------------------------------
    def current_user(authorization: str = Header(default="")) -> dict[str, Any]:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Please sign in.")
        try:
            user = accounts.user(accounts.authenticate(token, clock()))
        except AuthError as e:
            raise HTTPException(401, str(e))
        return {**user, "token": token}

    def instance(user: dict = Depends(current_user)):
        inst = open_instance(user["instance_path"])
        try:
            yield user, inst
        finally:
            inst.close()

    def graph_for(user: dict, inst: Instance):
        plan = PLANS[user["plan"]]
        return build_delegated_graph(inst.gate, inst.graph.checkpointer,
                                     drafter=drafter_factory(plan, inst))

    def result(out: dict, thread_id: str) -> dict[str, Any]:
        if "__interrupt__" in out:
            return {"id": thread_id, "status": "waiting_for_you", "prompt": out["__interrupt__"][0].value}
        return {"id": thread_id, "status": out.get("status"), "notices": out.get("notices", [])}

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    # ---- sign-in -------------------------------------------------------------
    @app.post("/auth/phone/start")
    def phone_start(body: PhoneStart):
        try:
            return {"phone": accounts.start_phone(body.phone, clock()), "sent": True}
        except AuthError as e:
            fail(e, 429 if "wait" in str(e) or "Too many" in str(e) else 400)

    @app.post("/auth/phone/verify")
    def phone_verify(body: PhoneVerify):
        try:
            return accounts.verify_phone(body.phone, body.code, clock())
        except AuthError as e:
            fail(e, 401)

    @app.post("/auth/google")
    def google(body: GoogleSignIn):
        try:
            return accounts.sign_in_google(body.id_token, clock())
        except AuthError as e:
            fail(e, 401)

    @app.post("/auth/link/phone")
    def link_phone(body: PhoneVerify, user: dict = Depends(current_user)):
        try:
            accounts.verify_phone(body.phone, body.code, clock(), link_to=user["id"])
            return accounts.user(user["id"])
        except AuthError as e:
            fail(e, 409 if "another account" in str(e) else 401)

    @app.post("/auth/link/google")
    def link_google(body: GoogleSignIn, user: dict = Depends(current_user)):
        try:
            accounts.sign_in_google(body.id_token, clock(), link_to=user["id"])
            return accounts.user(user["id"])
        except AuthError as e:
            fail(e, 409 if "another account" in str(e) else 401)

    @app.post("/auth/sign-out")
    def sign_out(user: dict = Depends(current_user)):
        accounts.sign_out(user["token"])
        return {"signed_out": True}

    # ---- account ---------------------------------------------------------
    @app.get("/me")
    def me(user: dict = Depends(current_user)):
        return {k: v for k, v in user.items() if k not in ("token", "instance_path")}

    @app.get("/usage")
    def usage(ui=Depends(instance)):
        from .gateway import ModelGateway
        user, inst = ui
        return ModelGateway(inst.conn, PLANS[user["plan"]], client=object(), clock=clock).usage_report()

    # ---- requests and approvals --------------------------------------------
    @app.post("/requests")
    def new_request(body: NewRequest, ui=Depends(instance)):
        user, inst = ui
        thread_id = f"req_{uuid.uuid4().hex[:12]}"
        request: dict[str, Any] = {"instruction": body.instruction}
        if body.context:
            request["context"] = body.context
        if body.deadline:
            request["deadline"] = body.deadline.isoformat()
        out = graph_for(user, inst).invoke({"request": request}, {"configurable": {"thread_id": thread_id}})
        return result(out, thread_id)

    @app.get("/approvals")
    def approvals(ui=Depends(instance)):
        _, inst = ui
        return [{"id": p["thread_id"], "tool": p["tool"], "args": p["args"],
                 "content_hash": p["content_hash"], "deadline": p["deadline"],
                 "remind_at": p["remind_at"], "status": p["status"]} for p in inst.gate.pending()]

    @app.post("/approvals/{thread_id}")
    def decide(thread_id: str, body: Decision, ui=Depends(instance)):
        user, inst = ui
        if thread_id not in {p["thread_id"] for p in inst.gate.pending()}:
            raise HTTPException(404, "No draft waiting with that id.")
        if body.action == "approve" and not body.content_hash:
            raise HTTPException(422, "Approving needs the content_hash of the draft you saw.")
        if body.action == "edit" and not body.args:
            raise HTTPException(422, "Editing needs the changed fields in args.")
        if body.action == "delay" and not body.until:
            raise HTTPException(422, "Delaying needs a time in until.")
        decision: dict[str, Any] = {"action": body.action, "at": clock().isoformat()}
        if body.content_hash:
            decision["content_hash"] = body.content_hash
        if body.args:
            decision["args"] = body.args
        if body.until:
            decision["until"] = body.until.isoformat()
        out = graph_for(user, inst).invoke(Command(resume=decision), {"configurable": {"thread_id": thread_id}})
        return result(out, thread_id)

    # ---- reminders and notifications ---------------------------------------
    @app.get("/reminders")
    def reminders(ui=Depends(instance)):
        _, inst = ui
        notifications(inst.conn)  # makes sure the tables exist
        rows = inst.conn.execute("SELECT id, text, due_at, status FROM reminders ORDER BY due_at").fetchall()
        return [{"id": r[0], "text": r[1], "due_at": r[2], "status": r[3]} for r in rows]

    @app.post("/reminders", status_code=201)
    def new_reminder(body: NewReminder, ui=Depends(instance)):
        user, inst = ui
        notifications(inst.conn)
        limit = PLANS[user["plan"]].active_reminders
        active = inst.conn.execute("SELECT COUNT(*) FROM reminders WHERE status='scheduled'").fetchone()[0]
        if limit is not None and active >= limit:
            raise HTTPException(403, f"Your plan allows {limit} active reminders.")
        rid = add_reminder(inst, body.text, body.due_at)
        return {"id": rid, "text": body.text, "due_at": body.due_at.isoformat(), "status": "scheduled"}

    @app.get("/notifications")
    def get_notifications(after: int = 0, ui=Depends(instance)):
        _, inst = ui
        return [n for n in notifications(inst.conn) if n["id"] > after]

    return app


def _default_app() -> FastAPI:
    import os
    from .auth import google_verifier
    from .sms_twilio import TwilioSmsSender
    data = Path(os.environ.get("AUTOPILOT_DATA_DIR", "data"))
    data.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(data / "control.db"), check_same_thread=False)
    twilio_ready = os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and (
        os.environ.get("TWILIO_MESSAGING_SERVICE_SID") or os.environ.get("TWILIO_FROM"))
    sms = TwilioSmsSender() if twilio_ready else SmsNotConfigured()
    return create_app(Accounts(conn, data / "instances", sms, google_verifier()))


class SmsNotConfigured:
    """Used until Twilio settings exist: the server still starts, and Google sign-in
    works; phone sign-in says it isn't available yet."""

    def send(self, to: str, text: str) -> None:
        raise AuthError("Phone sign-in isn't available yet. Please sign in with Google.")


def __getattr__(name: str):  # `uvicorn autopilot.api:app` builds the real app on first use
    if name == "app":
        return _default_app()
    raise AttributeError(name)
