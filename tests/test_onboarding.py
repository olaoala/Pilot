import hashlib
import hmac
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from autopilot import onboarding as ob
from autopilot.api import create_app
from autopilot.auth import Accounts
from autopilot.billing import Billing
from autopilot.entitlements import FREE, MAX, PRO
from tests.test_api import FakeSms, drafter_factory, fake_google

NOW = datetime(2026, 12, 6, 12, tzinfo=timezone.utc)

# Ajoke's own answers, as in the approved Figma design.
AJOKE = {
    "name": {"value": "Ajoke"}, "birthday": {"value": "03-12"}, "age_range": {"picked": ["25_34"]},
    "email": {"value": "ajoke@example.com"}, "device": {"value": "ios"},
    "wake": {"picked": ["05:30"]}, "sleep": {"picked": ["23:00"]}, "brief_time": {"picked": ["07:00"]},
    "jobs": {"picked": ["founder", "accountant"]},
    "founder_codes": {"picked": ["no"]}, "team_size": {"picked": ["solo"]},
    "acct_clients": {"picked": ["small_business"]}, "acct_busy": {"picked": ["month_end"]},
    "life": {"picked": ["pets", "fitness", "rent_bills"]}, "pets": {"picked": ["dog"]},
    "goal": {"value": "Get Robin to its first 100 users"}, "goal_category": {"picked": ["work"]},
    "goal_deadline": {"value": "2027-03-31"}, "goal_check_in": {"picked": ["monday"]},
    "tools_email": {"picked": ["gmail"]}, "tools_calendar": {"picked": ["google_calendar"]},
    "tools_messages": {"picked": ["whatsapp_personal"]}, "tools_notes": {"picked": ["notion"]},
}


def test_six_steps_and_no_phone_question():
    qs = ob.questions()
    assert [s["title"] for s in qs["steps"]] == ["About you", "What you do", "Automate", "Details", "Goal", "Tools"]
    by_id = {q["id"]: q for q in qs["questions"]}
    assert "phone" not in by_id   # detected by the app
    assert by_id["birthday"]["type"] == "birthday" and by_id["age_range"]["type"] == "dropdown"
    assert by_id["jobs"]["type"] == "search" and by_id["jobs"]["other"]
    assert [p["id"] for p in qs["plans"]] == ["free", "pro", "max"]


def test_every_job_group_gets_follow_up_questions():
    groups = {j["group"] for j in ob.JOBS} | {"custom"}
    followed = {g for q in ob.questions()["questions"] for g in (q.get("show_if") or {}).get("job_group", [])}
    assert groups <= followed
    labels = {j["label"] for j in ob.JOBS}
    assert {"Accountant", "Fish farmer", "Executive assistant", "CTO", "Nurse", "Freelancer"} <= labels


def test_follow_ups_show_only_for_the_jobs_picked():
    farmer = {"jobs": {"picked": ["fish_farmer"]}}
    qs = {q["id"]: q for q in ob.questions()["questions"]}
    assert ob.visible(qs["farm_what"], farmer) and not ob.visible(qs["acct_clients"], farmer)
    custom = {"jobs": {"picked": [], "custom": ["Fish smoker"]}}
    assert ob.visible(qs["office_day"], custom)


def test_automate_list_is_built_from_the_answers_with_reasons():
    out = ob.automate_options(AJOKE, include_coming=True)
    ids = [c["id"] for c in out["options"]]
    assert {"month_end", "chase_invoices", "pet_care", "workout_plan", "household_reminders"} <= set(ids)
    assert len(ids) == len(set(ids))   # overlapping answers merge into one option
    month_end = next(c for c in out["options"] if c["id"] == "month_end")
    assert month_end["why"] == "Because you're an accountant" and month_end["category_label"] == "Work"
    pets = next(c for c in out["options"] if c["id"] == "pet_care")
    assert pets["why"] == "Because you have pets" and pets["details"][0]["type"] == "date"
    assert "fish_feeding" not in ids and "farm_schedule" not in ids


def test_not_yet_live_automations_are_hidden_without_test_sign_in():
    out = ob.automate_options(AJOKE, include_coming=False)
    assert all(c["live"] for c in out["options"] + out["more"])


def test_tool_mapping_follows_what_the_person_uses():
    outlook = ob.tags_for({"tools_email": {"picked": ["outlook_mail"]}, "device": {"value": "android"}})
    assert ob.pick_tool("calendar", outlook).name.startswith("Outlook")
    assert ob.pick_tool("calendar", set()).name == "Your phone's calendar"
    assert ob.pick_tool("messaging", ob.tags_for({"device": {"value": "ios"}})).name == \
        "Share or paste messages to me"
    assert ob.pick_tool("push", outlook).name == "Android push notifications"


def test_analysis_greets_sums_up_and_suggests_a_plan():
    picks = ["month_end", "chase_invoices", "draft_replies", "pet_care", "workout_plan", "household_reminders"]
    a = ob.analyse(AJOKE, picks)
    assert a["greeting"] == "Hello there, Ajoke"
    assert a["summary"].startswith("I see you're a founder and an accountant who works on your own, and you have pets")
    assert a["suggested_plan"] == "pro" and "Free covers 3" in a["reason"]
    assert set(a["categories"]) == {"Work", "Money", "Home", "Health"}
    assert ob.analyse(AJOKE, picks[:2])["suggested_plan"] == "free"
    assert ob.analyse(AJOKE, ["log_sales"])["suggested_plan"] == "max"


def test_finish_keeps_picks_beyond_the_plan_waiting_and_upgrades_turn_them_on():
    conn = sqlite3.connect(":memory:")
    picks = [{"id": i} for i in ("month_end", "chase_invoices", "draft_replies", "pet_care", "log_sales")]
    picks[3]["settings"] = {"next_vet": {"value": "2026-12-14"}}
    out = ob.finish(conn, AJOKE, picks, FREE, preview=True, now=NOW)
    status = {t["template_id"]: t["status"] for t in out["tasks"]}
    assert status == {"month_end": "active", "chase_invoices": "active", "draft_replies": "active",
                      "pet_care": "needs_plan", "log_sales": "needs_plan"}
    assert out["goal"]["category"] == "work" and out["goal"]["check_in"] == "monday"
    assert out["brief"]["title"].startswith("Good morning, Ajoke") and out["brief"]["arrives"] == "Arrives at 7:00 AM"
    assert {a["name"] for a in out["apps"]} >= {"Gmail"}
    ob.apply_plan(conn, PRO)
    status = {t["template_id"]: t["status"] for t in ob.state(conn, NOW)["tasks"]}
    assert status["pet_care"] == "active" and status["log_sales"] == "needs_plan"   # stock tracking is Max
    ob.apply_plan(conn, MAX)
    assert all(t["status"] == "active" for t in ob.state(conn, NOW)["tasks"])


def test_real_accounts_keep_not_yet_live_picks_as_coming_soon():
    conn = sqlite3.connect(":memory:")
    out = ob.finish(conn, AJOKE, [{"id": "pet_care"}], FREE, preview=False, now=NOW)
    assert out["tasks"][0]["status"] == "coming_soon"


def test_finish_needs_a_name_and_a_pick():
    conn = sqlite3.connect(":memory:")
    with pytest.raises(ob.OnboardingError):
        ob.finish(conn, {**AJOKE, "name": {"value": ""}}, [{"id": "pet_care"}], FREE, preview=True)
    with pytest.raises(ob.OnboardingError):
        ob.finish(conn, AJOKE, [], FREE, preview=True)


def test_goal_is_filed_by_claude_when_available():
    parsed = ob.GoalPlan(category="health", understood_as="Filed under Health: run 5 km by March",
                         tasks=["Training plan"])
    client = SimpleNamespace(messages=SimpleNamespace(
        parse=lambda **kw: SimpleNamespace(stop_reason="end_turn", parsed_output=parsed)))
    gp, made_by = ob.plan_goal({"goal": "Run 5 km"}, FREE, client)
    assert made_by == "ai" and gp.category == "health"


# ---- over the API ---------------------------------------------------------------
class FakePaystack:
    def __init__(self):
        self.calls, self.result = [], {"status": "success", "amount": 1_450_000, "currency": "NGN"}

    def __call__(self, method, url, key, body):
        self.calls.append((method, url, body))
        if url.endswith("/initialize"):
            return {"status": True, "data": {"authorization_url": "https://checkout.paystack.com/abc"}}
        return {"status": True, "data": self.result}


def make(tmp_path, *, key=None, guest=True, clock=None):
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    accounts = Accounts(conn, tmp_path / "i", FakeSms(), fake_google)
    http = FakePaystack()
    billing = Billing(conn, key=lambda: key, http=http)
    client = TestClient(create_app(accounts, drafter_factory=drafter_factory, clock=clock or (lambda: NOW),
                                   guest_signin=guest, ai=lambda: False, billing=billing))
    return client, http, accounts


def test_onboarding_before_sign_in_then_finish(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.get("/onboarding/questions").json()["steps"][0]["title"] == "About you"
    opts = client.post("/onboarding/automate", json={"answers": AJOKE}).json()
    picks = [c["id"] for c in opts["options"][:5]]
    analysis = client.post("/onboarding/analyse", json={"answers": AJOKE, "picks": picks}).json()
    assert analysis["suggested_plan"] == "pro"
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.get("/onboarding", headers=h).json() is None
    r = client.post("/onboarding/finish", headers=h, json={"answers": AJOKE, "picks": [{"id": p} for p in picks]})
    assert r.status_code == 200
    assert [t["status"] for t in r.json()["tasks"]].count("active") == 3


def test_checkout_is_off_until_the_paystack_key_is_set(tmp_path):
    client, _, _ = make(tmp_path)
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.get("/plans").json()["payments_on"] is False
    r = client.post("/billing/checkout", headers=h, json={"plan": "pro", "email": "a@example.com"})
    assert r.status_code == 503 and "aren't switched on" in r.json()["detail"]


def test_test_accounts_can_try_pro_and_their_waiting_picks_turn_on(tmp_path):
    client, _, _ = make(tmp_path)
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    picks = [{"id": i} for i in ("month_end", "chase_invoices", "draft_replies", "pet_care")]
    client.post("/onboarding/finish", headers=h, json={"answers": AJOKE, "picks": picks})
    assert client.post("/billing/test-upgrade", headers=h, json={"plan": "pro"}).json() == {"plan": "pro"}
    assert client.get("/me", headers=h).json()["plan"] == "pro"
    assert all(t["status"] == "active" for t in client.get("/onboarding", headers=h).json()["tasks"])


def test_test_upgrade_is_closed_to_real_accounts(tmp_path):
    client, _, _ = make(tmp_path)
    h = {"Authorization": f"Bearer {client.post('/auth/google', json={'id_token': 'ada'}).json()['token']}"}
    assert client.post("/billing/test-upgrade", headers=h, json={"plan": "max"}).status_code == 404


def test_paystack_payment_upgrades_and_the_period_runs_out(tmp_path):
    now = {"t": NOW}
    client, http, _ = make(tmp_path, key="sk_test_x", clock=lambda: now["t"])
    h = {"Authorization": f"Bearer {client.post('/auth/google', json={'id_token': 'ada'}).json()['token']}"}
    r = client.post("/billing/checkout", headers=h, json={"plan": "pro", "period": "month",
                                                          "email": "ada@example.com"}).json()
    assert r["authorization_url"].startswith("https://checkout.paystack.com")
    assert http.calls[0][2]["amount"] == 1_450_000 and http.calls[0][2]["currency"] == "NGN"
    # Paystack tells us through the signed webhook.
    body = json.dumps({"event": "charge.success", "data": {"reference": r["reference"], "status": "success",
                                                            "amount": 1_450_000, "currency": "NGN"}}).encode()
    bad = client.post("/billing/paystack/webhook", content=body, headers={"x-paystack-signature": "nope"})
    assert bad.status_code == 401 and client.get("/me", headers=h).json()["plan"] == "free"
    sig = hmac.new(b"sk_test_x", body, hashlib.sha512).hexdigest()
    assert client.post("/billing/paystack/webhook", content=body, headers={"x-paystack-signature": sig}).json()["ok"]
    me = client.get("/me", headers=h).json()
    assert me["plan"] == "pro" and me["paid_until"].startswith("2027-01-05")
    # The app's own check after the pay page finds it already applied.
    assert client.get(f"/billing/verify/{r['reference']}", headers=h).json() == {"paid": True, "plan": "pro"}
    now["t"] = NOW + timedelta(days=31)
    h = {"Authorization": f"Bearer {client.post('/auth/google', json={'id_token': 'ada'}).json()['token']}"}
    assert client.get("/me", headers=h).json() | {"paid_until": None} == client.get("/me", headers=h).json()
    assert client.get("/me", headers=h).json()["plan"] == "free"


def test_a_payment_for_the_wrong_amount_is_not_applied(tmp_path):
    client, http, _ = make(tmp_path, key="sk_test_x")
    h = {"Authorization": f"Bearer {client.post('/auth/google', json={'id_token': 'ada'}).json()['token']}"}
    r = client.post("/billing/checkout", headers=h, json={"plan": "max", "period": "week",
                                                          "email": "ada@example.com"}).json()
    http.result = {"status": "success", "amount": 100, "currency": "NGN"}
    assert client.get(f"/billing/verify/{r['reference']}", headers=h).json() == {"paid": False, "plan": "free"}
