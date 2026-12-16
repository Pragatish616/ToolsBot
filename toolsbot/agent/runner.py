"""Runs tasks through the graph and turns interrupts into Slack approval cards."""
from __future__ import annotations

import logging
import threading
import traceback

from langgraph.types import Command

from .. import db
from ..config import settings
from ..detector.dataset import ACTION_INTENTS
from ..detector.model import predict
from ..llm.providers import model_name, provider
from ..ui import approvers, card_blocks, decided_blocks, mention_approvers, sink
from .graph import graph

log = logging.getLogger("toolsbot.runner")
_inflight: set[str] = set()
_lock = threading.Lock()


def worth_running(text: str, addressed: bool) -> bool:
    if addressed:
        return True
    cfg = settings()["listening"]
    intent, conf = predict(text)
    return cfg["notice_untagged_tasks"] and intent in ACTION_INTENTS and conf >= cfg["min_confidence"]


def start(text: str, user: str, channel: str, thread_ts: str | None, addressed: bool,
          msg_ts: str | None = None) -> str | None:
    """Start a task. Returns the task id, or None when the message is not for the agent."""
    text = text.strip()
    if not text or not worth_running(text, addressed):
        return None
    tid = db.new_task(text, user, channel, thread_ts)
    if msg_ts:
        sink().react(channel, msg_ts, "eyes")
    inp = {"task_id": tid, "text": text, "user": user, "channel": channel, "thread_ts": thread_ts,
           "addressed": addressed}
    _run(tid, inp, resumed=False)
    return tid


def _config(tid: str) -> dict:
    return {"configurable": {"thread_id": tid}, "recursion_limit": 40}


def _run(tid: str, inp, resumed: bool) -> None:
    g = graph()
    task = db.get_task(tid) or {}
    channel, thread = task.get("channel", ""), task.get("thread_ts")
    try:
        g.invoke(inp, _config(tid))
    except Exception as e:  # noqa: BLE001
        log.error("task %s failed: %s", tid, traceback.format_exc())
        db.update_task(tid, status="failed", result=str(e)[:1000])
        db.add_trace(tid, f"failed: {e}")
        sink().post(channel, f":x: Task `{tid}` failed: {str(e)[:500]}\nNothing else was changed. "
                             f"`/toolsbot why {tid}` shows the steps.", thread_ts=thread)
        return
    snap = g.get_state(_config(tid))
    vals = snap.values
    if vals.get("intent") == "ignore":
        db.update_task(tid, status="ignored")
        return
    if resumed and vals.get("results"):
        sink().post(channel, vals["results"][-1], thread_ts=thread)
    if snap.next:
        prop = vals["proposal"]
        task = db.get_task(tid)
        brain = f"{provider()} · {model_name()}"
        ts = sink().post(channel, f"{mention_approvers()} approval needed: {prop['title']}", thread_ts=thread,
                         blocks=card_blocks(task, prop, brain))
        db.update_task(tid, status="waiting_approval", card_ts=ts, summary=prop["title"])
    elif vals.get("reply"):
        sink().post(channel, vals["reply"], thread_ts=thread)


def resume(tid: str, decision: str, by: str, step: str = "") -> str | None:
    """Apply a tap. Returns an error message for the tapper, or None."""
    if approvers() and by not in approvers():
        return f"Only {mention_approvers()} can approve ToolsBot actions."
    with _lock:
        task = db.get_task(tid)
        if not task:
            return "I don't know that task."
        if tid in _inflight or task["status"] != "waiting_approval":
            return "That card was already handled."
        snap = graph().get_state(_config(tid))
        prop = snap.values.get("proposal") or {}
        if step and prop.get("step") and step != prop["step"]:
            return "That card is out of date."
        _inflight.add(tid)
        db.update_task(tid, status="running")
    try:
        if task.get("card_ts"):
            sink().update(task["channel"], task["card_ts"], f"{prop.get('title', '')}: {decision}",
                          blocks=decided_blocks(prop, decision, by))
        _run(tid, Command(resume={"decision": decision, "by": by}), resumed=True)
    finally:
        _inflight.discard(tid)
    return None


def pending() -> list[dict]:
    return db.recent_tasks(20, status="waiting_approval")
