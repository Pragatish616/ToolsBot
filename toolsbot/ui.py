"""Where the agent talks: Slack when a bot token is set, otherwise the console."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from .config import env, settings

log = logging.getLogger("toolsbot.ui")

RISK = {0: ":large_green_circle: Low (read-only/notes)", 1: ":large_blue_circle: Normal (reversible)",
        2: ":large_orange_circle: Elevated (changes access, code or your laptop)",
        3: ":red_circle: High (hard to undo)"}


class Sink:
    def __init__(self) -> None:
        self.client = None
        tok = env("SLACK_BOT_TOKEN")
        if tok:
            from slack_sdk import WebClient
            self.client = WebClient(token=tok)
        self._console: list[dict] = []          # kept for tests
        self._last_update: dict[str, float] = {}
        self._lock = threading.Lock()

    def post(self, channel: str, text: str, thread_ts: str | None = None, blocks: list | None = None,
             broadcast: bool = False) -> str:
        if self.client:
            try:
                r = self.client.chat_postMessage(channel=channel, text=text[:3900], thread_ts=thread_ts,
                                                 blocks=blocks, reply_broadcast=broadcast if thread_ts else None,
                                                 unfurl_links=False, unfurl_media=False)
                return r["ts"]
            except Exception:  # noqa: BLE001
                log.exception("Slack post failed")
                return ""
        ts = f"{time.time():.6f}"
        self._console.append({"ts": ts, "channel": channel, "thread": thread_ts, "text": text, "blocks": blocks})
        print(f"\n[slack #{channel}] {text}\n")
        return ts

    def update(self, channel: str, ts: str, text: str, blocks: list | None = None, throttle: float = 0) -> None:
        if not ts:
            return
        with self._lock:
            if throttle and time.time() - self._last_update.get(ts, 0) < throttle:
                return
            self._last_update[ts] = time.time()
        if self.client:
            try:
                self.client.chat_update(channel=channel, ts=ts, text=text[:3900], blocks=blocks)
            except Exception:  # noqa: BLE001
                log.exception("Slack update failed")
            return
        print(f"[slack update #{channel}] {text[:400]}")

    def react(self, channel: str, ts: str, emoji: str) -> None:
        if self.client and ts:
            try:
                self.client.reactions_add(channel=channel, timestamp=ts, name=emoji)
            except Exception:  # noqa: BLE001
                pass

    def dm(self, user: str, text: str, blocks: list | None = None) -> str:
        if not self.client:
            return self.post(f"dm-{user}", text, blocks=blocks)
        try:
            ch = self.client.conversations_open(users=user)["channel"]["id"]
            return self.post(ch, text, blocks=blocks)
        except Exception:  # noqa: BLE001
            log.exception("Slack DM failed")
            return ""


_sink: Sink | None = None


def sink() -> Sink:
    global _sink
    if _sink is None:
        _sink = Sink()
    return _sink


def approvers() -> list[str]:
    return settings()["approvals"]["approver_slack_ids"]


def mention_approvers() -> str:
    return " ".join(f"<@{u}>" for u in approvers()) or "the approver"


def card_blocks(task: dict, proposal: dict, brain: str) -> list[dict[str, Any]]:
    risk = int(proposal.get("risk", 1))
    blocks: list[dict[str, Any]] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"✋ {proposal['title']}"[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": proposal["summary"][:2900]}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Task*\n`{task['id']}`"},
            {"type": "mrkdwn", "text": f"*Requested by*\n{_who(task.get('requested_by'))}"},
            {"type": "mrkdwn", "text": f"*Risk*\n{RISK.get(risk, RISK[1])}"},
            {"type": "mrkdwn", "text": f"*Brain*\n{brain}"},
        ]},
    ]
    if proposal.get("preview"):
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": "```" + proposal["preview"][:2800] + "```"}})
    blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text":
                   f"Waiting for {mention_approvers()}. Nothing changes until you tap Approve."}]})
    approve: dict[str, Any] = {"type": "button", "action_id": "tb_approve", "style": "primary",
                               "text": {"type": "plain_text", "text": proposal.get("approve_label", "Approve")[:70]},
                               "value": f"{task['id']}|{proposal.get('step', '')}"}
    if risk >= settings()["approvals"]["confirm_risk_at_or_above"]:
        approve["confirm"] = {"title": {"type": "plain_text", "text": "Are you sure?"},
                              "text": {"type": "mrkdwn", "text": proposal.get("confirm", proposal["title"])[:300]},
                              "confirm": {"type": "plain_text", "text": "Yes, do it"},
                              "deny": {"type": "plain_text", "text": "Cancel"}}
    blocks.append({"type": "actions", "elements": [
        approve,
        {"type": "button", "action_id": "tb_reject", "style": "danger",
         "text": {"type": "plain_text", "text": "Reject"}, "value": f"{task['id']}|{proposal.get('step', '')}"},
    ]})
    return blocks


def decided_blocks(proposal: dict, decision: str, by: str) -> list[dict]:
    icon = ":white_check_mark: Approved" if decision == "approve" else ":no_entry_sign: Rejected"
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{proposal['title']}*\n{proposal['summary'][:2500]}"}},
        {"type": "context", "elements": [{"type": "mrkdwn",
                                          "text": f"{icon} by {_who(by)} at {time.strftime('%H:%M:%S')}"}]},
    ]


def _who(user: str | None) -> str:
    if not user:
        return "someone"
    return f"<@{user}>" if user.startswith(("U", "W")) else user
