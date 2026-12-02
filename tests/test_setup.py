import sqlite3
from types import SimpleNamespace

from autopilot.entitlements import FREE
from autopilot.setup import SetupPlan, TaskPlan, basic_plan, get_setup, make_setup


class FakeClient:
    def __init__(self, plan=None, fail=False):
        self.plan, self.fail, self.calls = plan, fail, []
        self.messages = self

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("model down")
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self.plan)


def test_ai_plan_is_used_and_unknown_connectors_are_dropped():
    plan = SetupPlan(summary="You run a bakery.", tasks=[TaskPlan(
        task="Answer orders", kind="delegated", connectors=["whatsapp", "telepathy", "whatsapp"],
        why="Orders come in on WhatsApp.", first_step="Reply to [customer] about their order")])
    client = FakeClient(plan)
    conn = sqlite3.connect(":memory:")
    out = make_setup(conn, "I run a bakery", ["Answer orders"], FREE, client)
    assert out["made_by"] == "ai"
    assert [c["id"] for c in out["plan"][0]["connectors"]] == ["whatsapp"]
    assert out["plan"][0]["connectors"][0]["status"] == "coming"
    call = client.calls[0]
    assert call["model"] == FREE.model and "<about>" in call["messages"][0]["content"]


def test_falls_back_to_basic_when_the_model_fails():
    conn = sqlite3.connect(":memory:")
    out = make_setup(conn, "I teach.", ["Email parents the weekly update"], FREE, FakeClient(fail=True))
    assert out["made_by"] == "basic"
    assert "email" in {c["id"] for c in get_setup(conn)["plan"][0]["connectors"]}


def test_basic_plan_always_picks_something():
    plan = basic_plan("Hi.", ["Sort out my life"])
    assert plan.tasks[0].connectors == ["email"]


def test_basic_plan_keeps_whatsapp_jobs_off_email_and_only_offers_drafts_it_can_make():
    plan = basic_plan("I sell cakes.", ["Reply to customer orders on WhatsApp", "Email Tolu the invoice"])
    whatsapp, email = plan.tasks
    assert whatsapp.connectors == ["whatsapp"] and whatsapp.first_step == ""
    assert email.connectors == ["email"] and email.first_step == "Email Tolu the invoice"
