"""Vendor MCP servers, run as clients inside the runtime so every call passes
the approval gate.

Plugin-first: Autopilot connects people to existing vendor MCP servers (GitHub,
Notion, Linear, Jira, Exa) instead of building its own connectors. The MCP
client lives here, inside the user's instance, never in a hosted connector on
the model provider's side, because a hosted connector would run tool calls
where the gate cannot see them.

Every tool gets a read or acting mark from Autopilot's own registry. Vendor
annotations such as readOnlyHint are only hints from a third party, so they are
never trusted to skip the gate. A tool the registry does not list is treated
as acting.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .gate import Tool

Mark = Literal["read", "acting"]


@dataclass
class McpServerSpec:
    name: str                       # e.g. "linear"; tools become "linear.create_issue"
    params: StdioServerParameters
    marks: dict[str, Mark] = field(default_factory=dict)


def _result_value(result: Any) -> Any:
    if getattr(result, "is_error", False):
        raise RuntimeError(" ".join(getattr(c, "text", "") for c in result.content))
    if getattr(result, "structured_content", None) is not None:
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    texts = [getattr(c, "text", None) for c in result.content]
    texts = [t for t in texts if t is not None]
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except ValueError:
            return texts[0]
    return texts


async def _with_session(spec: McpServerSpec, fn):
    async with stdio_client(spec.params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return await fn(session)


def _run(coro):
    # Prototype: one short-lived session per call. A long-lived session per
    # server comes with the real instance runtime.
    return asyncio.run(coro)


def load_mcp_tools(spec: McpServerSpec) -> list[Tool]:
    listed = _run(_with_session(spec, lambda s: s.list_tools()))
    tools = []
    for t in listed.tools:
        mark = spec.marks.get(t.name, "acting")

        def call(_name=t.name, **kwargs):
            return _result_value(_run(_with_session(spec, lambda s: s.call_tool(_name, kwargs))))

        tools.append(Tool(f"{spec.name}.{t.name}", read_only=(mark == "read"), fn=call))
    return tools
