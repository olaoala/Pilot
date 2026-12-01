"""Background runner: calls the wake-up once a minute for each user's instance.

    python -m autopilot.runner --db alice.db --db bola.db          # run until stopped
    python -m autopilot.runner --db alice.db --once                # one tick, e.g. from cron
    python -m autopilot.runner --instances-dir data/instances      # every user, new ones included

Wake-ups are reliable by design rather than by timing: `tick(now)` handles
everything due at or before `now`, so a tick that is late, or a runner that was
down for an hour, catches up on the next tick instead of missing anything. One
user's error is logged and doesn't stop the others.

In production each user's instance is its own container that sleeps when idle;
there the platform's scheduler wakes the instance and runs `--once`.
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from .gate import utcnow
from .runtime import open_instance
from .wakeup import tick

log = logging.getLogger("autopilot.runner")


def tick_all(db_paths: list[str | Path], now: datetime) -> dict[str, dict]:
    results: dict[str, dict] = {}
    for db in db_paths:
        try:
            inst = open_instance(db)
            try:
                results[str(db)] = tick(inst, now)
            finally:
                inst.close()
        except Exception as e:  # keep going for everyone else
            log.exception("tick failed for %s", db)
            results[str(db)] = {"error": str(e)}
    return results


def discover(instances_dir: str | Path) -> list[Path]:
    """Every user's instance database, found fresh each tick so new accounts are included."""
    return sorted(Path(instances_dir).glob("*.db"))


def run(db_paths: list[str | Path] | Callable[[], list], *, interval: float = 60.0, max_ticks: int | None = None,
        clock: Callable[[], datetime] = utcnow, sleep: Callable[[float], None] = time.sleep) -> int:
    ticks = 0
    while max_ticks is None or ticks < max_ticks:
        started = time.monotonic()
        paths = db_paths() if callable(db_paths) else db_paths
        results = tick_all(paths, clock())
        for db, r in results.items():
            if r.get("error") or any(r.get(k) for k in ("reminders", "nudged", "expired", "scheduled")):
                log.info("%s: %s", db, r)
        ticks += 1
        if max_ticks is None or ticks < max_ticks:
            sleep(max(0.0, interval - (time.monotonic() - started)))
    return ticks


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="autopilot.runner")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--db", action="append", help="a user's instance database")
    src.add_argument("--instances-dir", help="tick every user database in this folder")
    p.add_argument("--interval", type=float, default=60.0)
    p.add_argument("--once", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    source = a.db if a.db else (lambda: discover(a.instances_dir))
    run(source, interval=a.interval, max_ticks=1 if a.once else None)


if __name__ == "__main__":
    main()
