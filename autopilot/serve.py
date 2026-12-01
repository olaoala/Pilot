"""Start the whole backend in one process: the web API plus the reminder runner.

    python -m autopilot.serve

Settings come from the environment:
    PORT                    port for the API (default 8080)
    AUTOPILOT_DATA_DIR      where accounts and user data live (default "data";
                            on Fly.io this is the mounted volume, /data)
    ANTHROPIC_API_KEY       for Claude drafting
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_MESSAGING_SERVICE_SID or TWILIO_FROM

The runner runs in a background thread and finds every user's database on each
tick, so new accounts get reminders without a restart. One machine for the pilot;
per-user containers come later behind the same code.
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import uvicorn

from .runner import discover, run


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    data = Path(os.environ.get("AUTOPILOT_DATA_DIR", "data"))
    instances = data / "instances"
    instances.mkdir(parents=True, exist_ok=True)

    threading.Thread(target=run, args=(lambda: discover(instances),), daemon=True,
                     name="reminder-runner").start()

    from .api import _default_app
    uvicorn.run(_default_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    main()
