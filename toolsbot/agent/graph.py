"""The agent as a LangGraph state machine.

    detect -> recall -> prepare -> [approval]* -> execute -> remember -> END
                          \\-> reply (questions, chat) -----/

`approval` calls interrupt(): the graph stops, its state is saved in SQLite,
and the Slack card is posted. A tap resumes the same thread, even from a
different process (the MCP server and the Slack bot share the checkpoint).
"""
from __future__ import annotations

import logging
import sqlite3
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .. import db
from ..config import DATA_DIR, settings
from ..detector.dataset import ACTION_INTENTS
from ..detector.model import predict
from ..knowledge import rag
from ..memory import mag
from . import skills

log = logging.getLogger("toolsbot.graph")


class State(TypedDict, total=False):
    task_id: str
    text: str
    user: str
    channel: str
    thread_ts: str | None
    addressed: bool
    intent: str
    confidence: float
    knowledge: str
    knowledge_sources: list[str]
    memories: str
    reply: str
    proposal: dict | None
    decision: dict | None
    results: list[str]
    steps: int


# ---- nodes -----------------------------------------------------------------------

def detect(st: State) -> dict:
    intent, conf = predict(st["text"])
    cfg = settings()["listening"]
    if not st.get("addressed"):
        if intent not in ACTION_INTENTS or conf < cfg["min_confidence"] or not cfg["notice_untagged_tasks"]:
            intent = "ignore"
    elif intent in ACTION_INTENTS and conf < 0.35:
        intent = "question"          # addressed but unclear: answer instead of acting
    db.update_task(st["task_id"], intent=intent)
    db.add_trace(st["task_id"], f"detector: {intent} ({conf:.2f})")
    return {"intent": intent, "confidence": conf, "results": [], "steps": 0}


def recall(st: State) -> dict:
    hits = rag.search(st["text"])
    mems = mag.recall(st["text"])
    db.add_trace(st["task_id"], f"knowledge: {len(hits)} chunks, memory: {len(mems)} items")
    return {"knowledge": rag.format_context(hits), "knowledge_sources": [h.source for h in hits],
            "memories": mag.format_memories(mems)}


def prepare(st: State) -> dict:
    if st["intent"] in skills.ACTION_NOTICE and not st.get("addressed"):
        skills.say(st, skills.ACTION_NOTICE[st["intent"]])
    out = skills.PREPARE[st["intent"]](st)
    if "proposal" in out:
        db.add_trace(st["task_id"], f"prepared: {out['proposal']['step']}")
        return {"proposal": out["proposal"]}
    return {"reply": out.get("reply", ""), "proposal": None}


def approval(st: State) -> dict:
    decision = interrupt({"task_id": st["task_id"], "proposal": st["proposal"]})
    return {"decision": decision}


def execute(st: State) -> dict:
    prop, dec = st["proposal"], st["decision"] or {}
    approved = dec.get("decision") == "approve"
    db.add_trace(st["task_id"], f"{'approved' if approved else 'rejected'} {prop['step']} by {dec.get('by')}")
    out = skills.EXECUTE[prop["step"]](st, prop["data"], approved)
    results = list(st.get("results") or []) + [out["result"]]
    nxt = out.get("proposal") if approved else None
    if not nxt:
        db.update_task(st["task_id"], status="done" if approved else "rejected")
    return {"results": results, "proposal": nxt, "decision": None, "steps": st.get("steps", 0) + 1}


def remember(st: State) -> dict:
    if st["intent"] in ("question", "chat") and st.get("reply"):
        mag.add_episode(st["task_id"], "conversation",
                        f"<@{st['user']}> asked: {st['text'][:160]} | answered: {st['reply'][:200]}", {}, 3)
        db.update_task(st["task_id"], status="done", result=st["reply"][:2000])
    elif st.get("results"):
        db.update_task(st["task_id"], result="\n".join(st["results"])[:2000])
    elif st.get("reply"):
        db.update_task(st["task_id"], status="done", result=st["reply"][:2000])
    return {}


# ---- routing --------------------------------------------------------------------

def after_detect(st: State) -> str:
    return END if st["intent"] == "ignore" else "recall"


def after_prepare(st: State) -> str:
    return "approval" if st.get("proposal") else "remember"


def after_execute(st: State) -> str:
    return "approval" if st.get("proposal") and st.get("steps", 0) < 5 else "remember"


def build(checkpointer: Any = None):
    g = StateGraph(State)
    for name, fn in [("detect", detect), ("recall", recall), ("prepare", prepare), ("approval", approval),
                     ("execute", execute), ("remember", remember)]:
        g.add_node(name, fn)
    g.add_edge(START, "detect")
    g.add_conditional_edges("detect", after_detect, ["recall", END])
    g.add_edge("recall", "prepare")
    g.add_conditional_edges("prepare", after_prepare, ["approval", "remember"])
    g.add_edge("approval", "execute")
    g.add_conditional_edges("execute", after_execute, ["approval", "remember"])
    g.add_edge("remember", END)
    return g.compile(checkpointer=checkpointer)


_graph = None


def graph():
    global _graph
    if _graph is None:
        conn = sqlite3.connect(DATA_DIR / "checkpoints.db", check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        _graph = build(SqliteSaver(conn))
    return _graph
