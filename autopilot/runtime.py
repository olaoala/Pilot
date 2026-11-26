"""Wires one user's instance together: one SQLite file holds the checkpoints,
the gate's tables, the audit log and the outbox (per-user store, per 11A.6)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from .delegated import build_delegated_graph
from .gate import ApprovalGate
from .scheduled import Scheduler
from .tools import make_tools


@dataclass
class Instance:
    conn: sqlite3.Connection
    saver_conn: sqlite3.Connection
    gate: ApprovalGate
    graph: object
    scheduler: Scheduler

    def close(self) -> None:
        self.conn.close()
        self.saver_conn.close()


def open_instance(db_path: str | Path, extra_tools: list | None = None) -> Instance:
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    gate = ApprovalGate(conn, make_tools(conn) + list(extra_tools or []))
    # Separate connection: the checkpointer writes from LangGraph's worker threads.
    saver_conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(saver_conn)
    saver.setup()
    graph = build_delegated_graph(gate, saver)
    return Instance(conn, saver_conn, gate, graph, Scheduler(conn, gate))
