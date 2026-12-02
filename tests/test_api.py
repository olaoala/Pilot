import re
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from autopilot.api import create_app
from autopilot.auth import Accounts, AuthError
from autopilot.delegated import DraftError, template_drafter
from autopilot.runtime import open_instance
from autopilot.tools import outbox

NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
ADA = {"iss": "https://accounts.google.com", "sub": "g-1", "email": "ada@example.com", "email_verified": True}
BOLA = {**ADA, "sub": "g-2", "email": "bola@example.com"}


class FakeSms:
    def __init__(self):
        self.sent = []

    def send(self, to, text):
        self.sent.append((to, text))


def fake_google(token):
    claims = {"ada": ADA, "bola": BOLA}.get(token)
    if not claims:
        raise AuthError("Google sign-in couldn't be verified. Please try again.")
    return claims


def drafter_factory(plan, inst):
    def draft(request):
        if request["instruction"] == "fail":
            raise DraftError("The model declined to draft this.")
        return template_drafter({"to": ["bola@example.com"], "about": request["instruction"]})
    return draft


@pytest.fixture
def env(tmp_path):
    sms = FakeSms()
    clock = {"t": NOW}
    accounts = Accounts(sqlite3.connect(":memory:", check_same_thread=False), tmp_path / "inst", sms, fake_google)
    client = TestClient(create_app(accounts, drafter_factory=drafter_factory, clock=lambda: clock["t"]))
    return client, sms, clock, accounts


def sign_in(client, who="ada"):
    token = client.post("/auth/google", json={"id_token": who}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_phone_sign_in_flow(env):
    client, sms, _, _ = env
    r = client.post("/auth/phone/start", json={"phone": "0803 123 4567"})
    assert r.status_code == 200 and r.json()["phone"] == "+2348031234567"
    code = re.search(r"\b(\d{6})\b", sms.sent[-1][1]).group(1)
    assert client.post("/auth/phone/verify", json={"phone": "08031234567", "code": "999999" if code != "999999" else "000000"}).status_code == 401
    r = client.post("/auth/phone/verify", json={"phone": "08031234567", "code": code})
    assert r.status_code == 200 and r.json()["new_account"]
    me = client.get("/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert me["sign_ins"][0]["subject"] == "+2348031234567" and "instance_path" not in me


def test_code_requests_are_rate_limited(env):
    client, *_ = env
    client.post("/auth/phone/start", json={"phone": "08031234567"})
    assert client.post("/auth/phone/start", json={"phone": "08031234567"}).status_code == 429


def test_everything_else_needs_a_valid_session(env):
    client, *_ = env
    for path in ["/me", "/approvals", "/reminders", "/notifications", "/usage"]:
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/auth/google", json={"id_token": "forged"}).status_code == 401


def test_sign_out_ends_the_session(env):
    client, *_ = env
    h = sign_in(client)
    assert client.post("/auth/sign-out", headers=h).status_code == 200
    assert client.get("/me", headers=h).status_code == 401


def test_link_a_phone_to_a_google_account(env):
    client, sms, _, _ = env
    h = sign_in(client)
    client.post("/auth/phone/start", json={"phone": "08031234567"})
    code = re.search(r"\b(\d{6})\b", sms.sent[-1][1]).group(1)
    r = client.post("/auth/link/phone", headers=h, json={"phone": "08031234567", "code": code})
    assert {s["provider"] for s in r.json()["sign_ins"]} == {"google", "phone"}


def test_request_waits_for_approval_then_sends(env):
    client, _, _, accounts = env
    h = sign_in(client)
    r = client.post("/requests", headers=h, json={"instruction": "Can we move Friday's delivery?"}).json()
    assert r["status"] == "waiting_for_you"
    [pending] = client.get("/approvals", headers=h).json()
    assert pending["id"] == r["id"]

    assert client.post(f"/approvals/{r['id']}", headers=h, json={"action": "approve"}).status_code == 422
    done = client.post(f"/approvals/{r['id']}", headers=h,
                       json={"action": "approve", "content_hash": r["prompt"]["content_hash"]}).json()
    assert done["status"] == "done"
    assert client.get("/approvals", headers=h).json() == []
    inst = open_instance(accounts.user(accounts.authenticate(h["Authorization"][7:]))["instance_path"])
    assert len(outbox(inst.conn)) == 1
    inst.close()


def test_edit_then_approve_sends_the_edit(env):
    client, _, _, accounts = env
    h = sign_in(client)
    r = client.post("/requests", headers=h, json={"instruction": "Move delivery"}).json()
    edited = client.post(f"/approvals/{r['id']}", headers=h,
                         json={"action": "edit", "args": {"body": "My wording"}}).json()
    assert edited["status"] == "waiting_for_you" and edited["prompt"]["args"]["body"] == "My wording"
    client.post(f"/approvals/{r['id']}", headers=h,
                json={"action": "approve", "content_hash": edited["prompt"]["content_hash"]})
    inst = open_instance(accounts.user(accounts.authenticate(h["Authorization"][7:]))["instance_path"])
    assert outbox(inst.conn)[0]["body"] == "My wording"
    inst.close()


def test_reject_and_delay(env):
    client, *_ = env
    h = sign_in(client)
    a = client.post("/requests", headers=h, json={"instruction": "one"}).json()
    b = client.post("/requests", headers=h, json={"instruction": "two"}).json()
    assert client.post(f"/approvals/{a['id']}", headers=h, json={"action": "reject"}).json()["status"] == "rejected"
    until = (NOW + timedelta(hours=3)).isoformat()
    delayed = client.post(f"/approvals/{b['id']}", headers=h, json={"action": "delay", "until": until}).json()
    assert delayed["status"] == "waiting_for_you"
    [p] = client.get("/approvals", headers=h).json()
    assert p["status"] == "delayed" and p["remind_at"].startswith("2026-12-01T15:00")


def test_failed_draft_is_reported(env):
    client, *_ = env
    h = sign_in(client)
    r = client.post("/requests", headers=h, json={"instruction": "fail"}).json()
    assert r["status"] == "failed" and "nothing was proposed" in r["notices"][0]


def test_users_cannot_see_or_answer_each_others_drafts(env):
    client, *_ = env
    ada, bola = sign_in(client, "ada"), sign_in(client, "bola")
    r = client.post("/requests", headers=ada, json={"instruction": "private"}).json()
    assert client.get("/approvals", headers=bola).json() == []
    resp = client.post(f"/approvals/{r['id']}", headers=bola,
                       json={"action": "approve", "content_hash": r["prompt"]["content_hash"]})
    assert resp.status_code == 404
    assert len(client.get("/approvals", headers=ada).json()) == 1


def test_reminders_respect_the_free_plan_limit_and_fire(env):
    client, _, clock, accounts = env
    h = sign_in(client)
    for i in range(5):
        r = client.post("/reminders", headers=h, json={"text": f"r{i}", "due_at": (NOW + timedelta(minutes=i + 1)).isoformat()})
        assert r.status_code == 201
    r = client.post("/reminders", headers=h, json={"text": "r6", "due_at": NOW.isoformat()})
    assert r.status_code == 403 and "5 active reminders" in r.json()["detail"]
    assert len(client.get("/reminders", headers=h).json()) == 5

    from autopilot.wakeup import tick
    inst = open_instance(accounts.user(accounts.authenticate(h["Authorization"][7:]))["instance_path"])
    tick(inst, NOW + timedelta(minutes=1))
    inst.close()
    notes = client.get("/notifications", headers=h).json()
    assert [n["text"] for n in notes] == ["r0"]
    assert client.get("/notifications", headers=h, params={"after": notes[-1]["id"]}).json() == []
    # a fired reminder frees a slot
    assert client.post("/reminders", headers=h, json={"text": "r6", "due_at": NOW.isoformat()}).status_code == 201


def test_usage_starts_empty(env):
    client, *_ = env
    h = sign_in(client)
    u = client.get("/usage", headers=h).json()
    assert u["spent_usd"] == 0 and u["budget_usd"] == 2.0


def test_health_check_needs_no_sign_in(env):
    client, *_ = env
    assert client.get("/healthz").json() == {"ok": True}


def test_server_starts_with_no_keys_at_all(tmp_path, monkeypatch):
    import autopilot.api as api
    for k in ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_MESSAGING_SERVICE_SID", "TWILIO_FROM",
              "ANTHROPIC_API_KEY"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("AUTOPILOT_DATA_DIR", str(tmp_path))
    client = TestClient(api._default_app())
    assert client.get("/healthz").json() == {"ok": True}
    r = client.post("/auth/phone/start", json={"phone": "08031234567"})
    assert r.status_code == 400 and "Google" in r.json()["detail"]


def test_without_a_claude_key_requests_get_a_basic_draft_that_still_waits(tmp_path, monkeypatch):
    import autopilot.api as api
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    accounts = Accounts(sqlite3.connect(":memory:", check_same_thread=False), tmp_path / "i", FakeSms(), fake_google)
    client = TestClient(api.create_app(accounts, clock=lambda: NOW))   # the real drafter factory
    h = sign_in(client)
    assert client.get("/status").json()["ai"] is False
    r = client.post("/requests", headers=h, json={"instruction": "Email bola@example.com about Friday"}).json()
    assert r["status"] == "waiting_for_you"
    args = r["prompt"]["args"]
    assert args["to"] == ["bola@example.com"] and "Basic draft" in args["body"]
    r = client.post("/requests", headers=h, json={"instruction": "Tell Bola I'm running late"}).json()
    assert r["prompt"]["args"]["to"] == ["[who should get this?]"]
    assert client.post("/reminders", headers=h, json={"text": "x", "due_at": NOW.isoformat()}).status_code == 201


def test_test_sign_in_is_off_unless_switched_on(env):
    client, *_ = env
    assert client.post("/auth/guest").status_code == 404
    assert client.get("/status").json()["test_sign_in"] is False


def test_test_sign_in_makes_separate_throwaway_accounts_up_to_a_limit(tmp_path):
    accounts = Accounts(sqlite3.connect(":memory:", check_same_thread=False), tmp_path / "i", FakeSms(), fake_google)
    client = TestClient(create_app(accounts, drafter_factory=drafter_factory, clock=lambda: NOW,
                                   guest_signin=True, guest_limit=2))
    assert client.get("/status").json()["test_sign_in"] is True
    a = client.post("/auth/guest").json()
    b = client.post("/auth/guest").json()
    assert a["new_account"] and b["new_account"] and a["user_id"] != b["user_id"]
    r = client.post("/auth/guest")
    assert r.status_code == 403 and "full" in r.json()["detail"]
    ha = {"Authorization": f"Bearer {a['token']}"}
    hb = {"Authorization": f"Bearer {b['token']}"}
    rid = client.post("/requests", headers=ha, json={"instruction": "hi"}).json()["id"]
    assert client.get("/approvals", headers=hb).json() == []
    assert client.post(f"/approvals/{rid}", headers=hb, json={"action": "reject"}).status_code == 404


def test_setup_picks_tools_and_is_saved(env, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    client, *_ = env
    h = sign_in(client)
    assert client.get("/setup", headers=h).json() is None
    assert {c["id"] for c in client.get("/catalog").json()} >= {"email", "reminders", "whatsapp"}
    body = {"about": "I run a small bakery in Lagos.",
            "tasks": ["Reply to customer orders on WhatsApp", "Remind me to pay suppliers every Friday",
                      "Email clients their invoices"]}
    plan = client.post("/setup", headers=h, json=body).json()
    assert plan["made_by"] == "basic" and len(plan["plan"]) == 3
    ids = [{c["id"] for c in t["connectors"]} for t in plan["plan"]]
    assert "whatsapp" in ids[0] and "reminders" in ids[1] and "email" in ids[2]
    assert plan["plan"][1]["kind"] == "scheduled"
    assert client.get("/setup", headers=h).json()["about"] == body["about"]
    body["tasks"].append("A fourth task")
    r = client.post("/setup", headers=h, json=body)
    assert r.status_code == 403 and "3 tasks" in r.json()["detail"]
