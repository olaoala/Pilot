import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from autopilot.entitlements import FREE, PAID, Entitlements, LimitReached


def ent(plan=FREE):
    return Entitlements(sqlite3.connect(":memory:"), plan)


@pytest.mark.parametrize("kind,limit", [("goal", 1), ("task", 3), ("reminder", 5)])
def test_free_plan_item_limits(kind, limit):
    e = ent()
    ids = [e.add(kind, f"{kind} {i}") for i in range(limit)]
    with pytest.raises(LimitReached):
        e.add(kind, "one too many")
    e.finish(ids[0])  # finishing one frees a slot
    e.add(kind, "replacement")


def test_paid_plan_is_uncapped():
    e = ent(PAID)
    for i in range(20):
        e.add("task", str(i))


def test_whatsapp_replies_reset_daily():
    e = ent()
    day = datetime(2026, 11, 25, 9, tzinfo=timezone.utc)
    for i in range(35):
        e.use_whatsapp("reply", day + timedelta(minutes=i))
    with pytest.raises(LimitReached):
        e.use_whatsapp("reply", day + timedelta(hours=5))
    e.use_whatsapp("reply", day + timedelta(days=1))


def test_whatsapp_proactive_resets_monthly():
    e = ent()
    start = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
    for i in range(35):
        e.use_whatsapp("proactive", start + timedelta(hours=i))
    with pytest.raises(LimitReached):
        e.use_whatsapp("proactive", datetime(2026, 11, 30, 9, tzinfo=timezone.utc))
    e.use_whatsapp("proactive", datetime(2026, 12, 1, 9, tzinfo=timezone.utc))
    # replies are counted separately
    e.use_whatsapp("reply", datetime(2026, 11, 30, 10, tzinfo=timezone.utc))
