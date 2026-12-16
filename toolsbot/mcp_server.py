"""MCP server: lets Claude Code, Codex or any MCP client use ToolsBot.

Requests still go through the same approval gate: a write sends an approval
card to Slack, and nothing happens until the approver taps it on their phone.

    claude mcp add toolsbot -- <path>\\.venv\\Scripts\\python.exe -m toolsbot mcp
"""
from __future__ import annotations

import json

try:                                   # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                    # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from . import db
from .agent import runner
from .config import env
from .knowledge import rag
from .memory import mag
from .ui import sink

mcp = _Server("toolsbot")


@mcp.tool()
def request_task(request: str) -> str:
    """Ask ToolsBot to do something (create a repo with a README, add a collaborator, change a README or
    a file, set up a Docker environment and base prototype, remember a fact, send an email). Any change is
    sent to the human approver in Slack first. Returns the task id and its status."""
    channel = env("TOOLSBOT_MCP_CHANNEL")
    if not channel:
        return "Set TOOLSBOT_MCP_CHANNEL in .env to the Slack channel id where approval cards should go."
    head = sink().post(channel, f":robot_face: Request from a coding agent (MCP): _{request}_")
    tid = runner.start(request, "coding-agent (MCP)", channel, head or None, True)
    t = db.get_task(tid) if tid else None
    if not t:
        return "ToolsBot did not treat that as a task."
    return json.dumps({"task_id": tid, "status": t["status"], "summary": t.get("summary"),
                       "result": t.get("result"), "note": "waiting_approval means a card is on the approver's phone"})


@mcp.tool()
def task_status(task_id: str) -> str:
    """Status, steps and result of a ToolsBot task."""
    t = db.get_task(task_id.upper())
    if not t:
        return "unknown task"
    return json.dumps({k: t[k] for k in ("id", "status", "intent", "summary", "result")} |
                      {"trace": json.loads(t["trace"] or "[]")})


@mcp.tool()
def search_knowledge(query: str) -> str:
    """Search the team's project and institution documents (RAG)."""
    return rag.format_context(rag.search(query)) or "no matches"


@mcp.tool()
def recall_memory(query: str) -> str:
    """Recall past work, saved facts and daily reflections (MAG)."""
    return mag.format_memories(mag.recall(query)) or "no memories yet"


@mcp.tool()
def list_commits() -> str:
    """Commits and merges ToolsBot has made."""
    return json.dumps(mag.commits(), default=str)


def run() -> None:
    mcp.run()
