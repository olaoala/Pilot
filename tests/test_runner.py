from datetime import datetime, timedelta, timezone

from autopilot.runner import run, tick_all
from autopilot.runtime import open_instance
from autopilot.wakeup import add_reminder, notifications

T0 = datetime(2026, 11, 30, 7, tzinfo=timezone.utc)


def make_user(path, due):
    inst = open_instance(path)
    add_reminder(inst, "Morning stock count", due)
    inst.close()


def fired(path):
    inst = open_instance(path)
    try:
        return [n for n in notifications(inst.conn) if n["kind"] == "reminder"]
    finally:
        inst.close()


def test_runner_ticks_every_interval_and_fires_on_time(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    make_user(a, T0 + timedelta(minutes=1))
    make_user(b, T0 + timedelta(minutes=2))
    clock = {"t": T0}
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        clock["t"] += timedelta(minutes=1)

    assert run([a, b], max_ticks=3, clock=lambda: clock["t"], sleep=fake_sleep) == 3
    assert len(sleeps) == 2 and all(0 < s <= 60 for s in sleeps)
    assert fired(a)[0]["at"] == (T0 + timedelta(minutes=1)).isoformat()
    assert fired(b)[0]["at"] == (T0 + timedelta(minutes=2)).isoformat()


def test_runner_catches_up_after_downtime(tmp_path):
    a = tmp_path / "a.db"
    make_user(a, T0)
    tick_all([a], T0 + timedelta(hours=3))  # runner was down for three hours
    assert len(fired(a)) == 1


def test_one_broken_user_does_not_stop_the_others(tmp_path):
    good, bad = tmp_path / "good.db", tmp_path / "missing_dir" / "bad.db"
    make_user(good, T0)
    results = tick_all([bad, good], T0)
    assert "error" in results[str(bad)]
    assert results[str(good)]["reminders"] == [1]


def test_runner_discovers_new_users_each_tick(tmp_path):
    from autopilot.runner import discover
    d = tmp_path / "instances"
    d.mkdir()
    make_user(d / "a.db", T0)
    clock = {"t": T0}

    def fake_sleep(_):
        make_user(d / "b.db", T0)          # a new user signs up between ticks
        clock["t"] += timedelta(minutes=1)

    run(lambda: discover(d), max_ticks=2, clock=lambda: clock["t"], sleep=fake_sleep)
    assert len(fired(d / "a.db")) == 1 and len(fired(d / "b.db")) == 1
