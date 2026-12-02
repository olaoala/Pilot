import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from autopilot import onboarding as ob
from autopilot.api import create_app
from autopilot.auth import Accounts
from autopilot.entitlements import FREE, LimitReached
from tests.test_api import FakeSms, drafter_factory, fake_google

NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)

# Ajoke's demo answers from the design doc.
AJOKE = {
    "role": {"picked": ["founder", "pet_owner"]},
    "founder_codes": {"picked": ["yes"]},
    "team_size": {"picked": ["2_10"]},
    "categories": {"picked": ["personal", "home", "work", "business"]},
    "pains_work": {"picked": ["messages", "chasing", "reports", "code_reviews"]},
    "pains_personal": {"picked": ["pet_care"]},
    "tools": {"picked": ["gmail", "google_calendar", "google_docs", "github", "whatsapp_personal"]},
    "phone": {"picked": ["ios"]},
    "never_touch": {"picked": ["finance"]},
    "wake": {"picked": ["05:00"]}, "sleep": {"picked": ["23:00"]}, "brief_time": {"picked": ["06:00"]},
}


def test_questions_follow_the_design():
    qs = ob.questions()
    assert [s["title"] for s in qs["steps"]] == [
        "Sign up", "About you", "Your categories", "What eats your time", "Tools you already use",
        "Pick your tasks", "Set up each task", "Permissions and preferences"]
    by_id = {q["id"]: q for q in qs["questions"]}
    assert by_id["role"]["type"] == "multi" and by_id["role"]["other"]
    assert by_id["founder_codes"]["show_if"] == {"role": ["founder"]}
    assert {q["category"] for q in qs["questions"] if q.get("category")} >= {"work", "business", "personal", "home"}
    assert all(q["type"] in ("multi", "single") for q in qs["questions"])


def test_catalogue_has_the_designs_starter_tasks():
    assert len([t for t in ob.CATALOG if t.kind == "repetitive"]) >= 14
    assert len([t for t in ob.CATALOG if t.kind == "scheduled"]) >= 6
    assert ob.BY_ID["update_to_others"].plan == "paid"


def test_ajokes_answers_rank_her_demo_tasks_first_with_her_named_tools():
    rec = ob.recommend(AJOKE, preview=True)
    top = [c["id"] for c in rec["suggested"][:6]]
    assert "draft_replies" in top and "follow_up" in top
    reply = next(c for c in rec["suggested"] if c["id"] == "draft_replies")
    assert {t["tool"] for t in reply["tools"]} >= {"Gmail", "Claude Haiku 5.5"}
    assert reply["acts_text"] == "Asks you first" and reply["preview"] and reply["available_from"].startswith("Phase 2")
    clash = next(c for c in rec["suggested"] + rec["more"] if c["id"] == "calendar_clashes")
    assert clash["tools"][0]["tool"] == "Google Calendar"


def test_tool_mapping_follows_what_the_person_uses():
    outlook = ob.tags_for({"tools": {"picked": ["outlook_mail"]}, "phone": {"picked": ["android"]}})
    assert ob.pick_tool("calendar", outlook).name.startswith("Outlook")
    assert ob.pick_tool("calendar", set()).name == "Your phone's calendar"
    paste = ob.pick_tool("messaging", ob.tags_for({"phone": {"picked": ["ios"]}}))
    assert paste.name == "Share or paste messages to me"
    assert ob.pick_tool("email", set()) is None
    assert ob.pick_tool("push", outlook).name == "Android push notifications"


def test_a_task_whose_required_tool_is_missing_drops_down_and_says_why():
    rec = ob.recommend({"pains_work": {"picked": ["email"]}}, preview=True)
    inbox = next(c for c in rec["suggested"] + rec["more"] if c["id"] == "inbox_sort")
    assert "Gmail" in inbox["missing"] and inbox["score"] < 0


def test_real_free_accounts_only_see_live_tasks():
    rec = ob.recommend(AJOKE, preview=False)
    assert all(c["live"] for c in rec["suggested"] + rec["more"])


def test_finish_enforces_the_free_plan_and_builds_the_brief():
    conn = sqlite3.connect(":memory:")
    picks = [{"id": "draft_replies", "settings": {"whose": {"picked": ["clients", "investors"]}}},
             {"id": "follow_up", "settings": {"after": {"picked": ["2d"]}}},
             {"id": "pet_care"}]
    with pytest.raises(LimitReached):
        ob.finish(conn, AJOKE, picks + [{"id": "journal"}], None, FREE, preview=True)
    with pytest.raises(LimitReached):
        ob.finish(conn, AJOKE, [{"id": "update_to_others"}], None, FREE, preview=True)
    with pytest.raises(ob.OnboardingError):
        ob.finish(conn, AJOKE, picks, None, FREE, preview=False)   # not live yet for real accounts
    goal = {"goal": "Launch the calories demo", "deadline": "February 20", "done": "Ten people use it"}
    out = ob.finish(conn, AJOKE, picks, goal, FREE, preview=True, now=NOW)
    assert [t["template_id"] for t in out["tasks"]] == ["draft_replies", "follow_up", "pet_care"]
    assert out["goal"]["category"] == "work" and out["goal"]["made_by"] == "basic"
    assert out["goal"]["understood_as"] == "Filed under Work: Launch the calories demo by February 20"
    assert out["brief"]["arrives"] == "Arrives at 6 a.m."
    assert out["brief"]["lines"][0]["task"] == "Goal: Launch the calories demo"
    assert out["tasks"][0]["try_it"]
    again = ob.finish(conn, AJOKE, picks[:1], None, FREE, preview=True, now=NOW)   # swapping replaces
    assert len(again["tasks"]) == 1


def test_goal_is_filed_by_claude_when_available():
    parsed = ob.GoalPlan(category="fitness", understood_as="Filed under Fitness: run 5 km by March",
                         tasks=["Training plan"])
    client = SimpleNamespace(messages=SimpleNamespace(
        parse=lambda **kw: SimpleNamespace(stop_reason="end_turn", parsed_output=parsed)))
    gp, made_by = ob.plan_goal({"goal": "Run 5 km"}, FREE, client)
    assert made_by == "ai" and gp.category == "fitness"


def test_onboarding_over_the_api_for_a_test_account(tmp_path):
    accounts = Accounts(sqlite3.connect(":memory:", check_same_thread=False), tmp_path / "i", FakeSms(), fake_google)
    client = TestClient(create_app(accounts, drafter_factory=drafter_factory, clock=lambda: NOW,
                                   guest_signin=True, ai=lambda: False))
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.get("/onboarding", headers=h).json() is None
    assert client.get("/onboarding/questions", headers=h).json()["steps"][1]["title"] == "About you"
    rec = client.post("/onboarding/recommend", headers=h, json={"answers": AJOKE}).json()
    assert rec["suggested"] and rec["suggested"][0]["preview"]
    r = client.post("/onboarding/finish", headers=h, json={"answers": AJOKE, "picks": [
        {"id": "draft_replies"}, {"id": "follow_up"}, {"id": "weekly_plan"}, {"id": "journal"}]})
    assert r.status_code == 403
    r = client.post("/onboarding/finish", headers=h, json={"answers": AJOKE, "picks": [{"id": "draft_replies"}]})
    assert r.status_code == 200 and client.get("/onboarding", headers=h).json()["tasks"][0]["name"]
