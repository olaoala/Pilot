from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from autopilot.claude_drafter import EMAIL_TOOL, ClaudeDrafter, DraftError
from autopilot.entitlements import MAX, PRO, FREE, PAID, LimitReached
from autopilot.gateway import ModelGateway, cost_usd
from autopilot.runtime import open_instance

NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self, input_tokens=1000, output_tokens=200, parsed=None):
        self.calls = []
        usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                cache_read_input_tokens=0, cache_creation_input_tokens=0)
        self._resp = SimpleNamespace(usage=usage, stop_reason="end_turn", parsed_output=parsed)
        self.messages = SimpleNamespace(parse=self._call, create=self._call)

    def _call(self, **kw):
        self.calls.append(kw)
        return self._resp


@pytest.fixture
def conn(tmp_path):
    inst = open_instance(tmp_path / "u.db")
    yield inst.conn
    inst.close()


def test_cost_is_computed_from_usage():
    u = SimpleNamespace(input_tokens=1_000_000, output_tokens=1_000_000,
                        cache_read_input_tokens=0, cache_creation_input_tokens=0)
    assert cost_usd("claude-haiku-5-5", u) == pytest.approx(0.60)
    assert cost_usd("claude-sonnet-5-5", u) == pytest.approx(12.00)


def test_each_call_is_recorded_with_its_cost(conn):
    gw = ModelGateway(conn, FREE, FakeClient(), clock=lambda: NOW)
    gw.messages.parse(max_tokens=10, messages=[], purpose="draft")
    gw.messages.create(max_tokens=10, messages=[])
    report = gw.usage_report()
    haiku = report["by_model"]["claude-haiku-5-5"]
    assert haiku["calls"] == 2 and haiku["input_tokens"] == 2000
    assert report["spent_usd"] == pytest.approx(2 * (1000 * 0.10 + 200 * 0.50) / 1e6)
    assert report["budget_usd"] == 0.50


def test_free_plan_is_refused_once_the_monthly_budget_is_spent(conn):
    # One huge call costs $2.50, past the $0.50 free budget.
    client = FakeClient(input_tokens=5_000_000, output_tokens=4_000_000)
    gw = ModelGateway(conn, FREE, client, clock=lambda: NOW)
    gw.messages.create(max_tokens=10, messages=[])
    with pytest.raises(LimitReached, match="allowance"):
        gw.messages.create(max_tokens=10, messages=[])
    assert len(client.calls) == 1  # the refused call never reached the provider


def test_budget_resets_next_month(conn):
    client = FakeClient(input_tokens=5_000_000, output_tokens=4_000_000)
    now = {"t": NOW}
    gw = ModelGateway(conn, FREE, client, clock=lambda: now["t"])
    gw.messages.create(max_tokens=10, messages=[])
    now["t"] = datetime(2026, 12, 1, 0, 1, tzinfo=timezone.utc)
    gw.messages.create(max_tokens=10, messages=[])
    assert len(client.calls) == 2


def test_pro_and_max_use_sonnet_with_their_own_caps(conn):
    assert PRO.model == MAX.model == "claude-sonnet-5-5"
    assert (PRO.monthly_model_budget_usd, MAX.monthly_model_budget_usd) == (4.00, 10.00)
    client = FakeClient(input_tokens=500_000, output_tokens=200_000)  # $3.00 on Sonnet
    gw = ModelGateway(conn, PRO, client, clock=lambda: NOW)
    gw.messages.create(max_tokens=10, messages=[])
    gw.messages.create(max_tokens=10, messages=[])   # $3 spent, under $4: allowed
    with pytest.raises(LimitReached):
        gw.messages.create(max_tokens=10, messages=[])  # $6 spent, past $4


def test_paid_plan_uses_sonnet_and_is_not_capped(conn):
    client = FakeClient(input_tokens=5_000_000, output_tokens=4_000_000)
    gw = ModelGateway(conn, PAID, client, clock=lambda: NOW)
    for _ in range(3):
        gw.messages.create(max_tokens=10, messages=[])
    assert {c["model"] for c in client.calls} == {"claude-sonnet-5-5"}


def test_drafter_through_gateway_reports_a_used_up_allowance(conn):
    gw = ModelGateway(conn, FREE, FakeClient(input_tokens=5_000_000, output_tokens=4_000_000),
                      clock=lambda: NOW)
    gw.messages.create(max_tokens=10, messages=[])
    with pytest.raises(DraftError, match="allowance"):
        ClaudeDrafter(FREE, [EMAIL_TOOL], gw)({"instruction": "Email Bola"})
