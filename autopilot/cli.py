"""Small CLI that drives the prototype across separate processes, to show a
pending approval surviving a restart.

  python -m autopilot.cli --db demo.db propose T1 --to bola@example.com --about "Can we move Friday's delivery to Monday?"
  python -m autopilot.cli --db demo.db pending
  python -m autopilot.cli --db demo.db respond T1 approve
  python -m autopilot.cli --db demo.db outbox
"""
from __future__ import annotations

import argparse
import json

from langgraph.types import Command

from .runtime import open_instance
from .tools import outbox


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="autopilot")
    p.add_argument("--db", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("propose"); pr.add_argument("thread")
    pr.add_argument("--to", action="append", required=True); pr.add_argument("--about", required=True)
    pr.add_argument("--subject"); pr.add_argument("--deadline")
    sub.add_parser("pending")
    rs = sub.add_parser("respond"); rs.add_argument("thread")
    rs.add_argument("action", choices=["approve", "edit", "reject", "delay", "expire"])
    rs.add_argument("--body"); rs.add_argument("--until"); rs.add_argument("--at")
    sub.add_parser("outbox")
    au = sub.add_parser("audit"); au.add_argument("thread", nargs="?")
    a = p.parse_args(argv)

    inst = open_instance(a.db)
    try:
        if a.cmd == "propose":
            req = {"to": a.to, "about": a.about}
            if a.subject: req["subject"] = a.subject
            if a.deadline: req["deadline"] = a.deadline
            out = inst.graph.invoke({"request": req}, {"configurable": {"thread_id": a.thread}})
            print(json.dumps(out["__interrupt__"][0].value, indent=2))
        elif a.cmd == "pending":
            print(json.dumps(inst.gate.pending(), indent=2, default=str))
        elif a.cmd == "respond":
            d: dict = {"action": a.action}
            if a.body: d["args"] = {"body": a.body}
            if a.until: d["until"] = a.until
            if a.at: d["at"] = a.at
            out = inst.graph.invoke(Command(resume=d), {"configurable": {"thread_id": a.thread}})
            if "__interrupt__" in out:
                print(json.dumps({"waiting": out["__interrupt__"][0].value}, indent=2))
            else:
                print(json.dumps({"status": out["status"], "notices": out.get("notices")}, indent=2))
        elif a.cmd == "outbox":
            print(json.dumps(outbox(inst.conn), indent=2))
        elif a.cmd == "audit":
            for e in inst.gate.audit_trail(a.thread):
                print(e["seq"], e["event"], e["thread_id"], e["auth_id"] or "", json.dumps(e["detail"]))
    finally:
        inst.close()


if __name__ == "__main__":
    main()
