"""Configuration: toolsbot.yaml for behaviour, .env for secrets."""
from __future__ import annotations

import copy
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TOOLSBOT_DATA", ROOT / ".toolsbot"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DEFAULTS: dict[str, Any] = {
    "llm": {
        "provider": "ollama",            # ollama | claude | openai
        "model": "qwen3.5:9b",
        "ollama_url": "http://127.0.0.1:11434",
        "context_tokens": 16384,
        "thinking": "auto",              # auto | on | off
        "claude_model": "claude-opus-5-5",
        "openai_model": "gpt-5",
        "timeout_seconds": 300,
    },
    "thermal": {
        "enabled": True,
        "check_every_seconds": 5,
        "cooldown_at_c": 80,
        "pause_at_c": 83,
        "resume_below_c": 75,
        "cooldown_delay_seconds": 4,
        "if_unreadable": "cooldown",     # cooldown | normal
    },
    "github": {
        "owner": "",                     # empty = the signed-in account
        "private_repos": True,
        "reviewers": [],                 # GitHub logins asked to review PRs
    },
    "listening": {
        "channels": [],                  # empty = every channel the bot is in
        "notice_untagged_tasks": True,
        "min_confidence": 0.55,
    },
    "approvals": {
        "approver_slack_ids": [],        # also read from APPROVER_SLACK_IDS
        "confirm_risk_at_or_above": 2,
    },
    "project_mode": {
        "projects_dir": str(Path.home() / "ToolsBot" / "projects"),
        "base_port": 8100,
        "open_in_vscode": True,
    },
    "knowledge": {
        "folder": str(ROOT / "knowledge"),
        "embedding_model": "bge-m3",
        "top_k": 4,
        "chunk_chars": 900,
    },
    "memory": {
        "recall_top_k": 5,
        "weights": {"relevance": 1.0, "recency": 0.5, "importance": 0.8},
        "recency_decay_per_hour": 0.995,
        "facts_need_approval": True,
        "daily_reflection": True,
        "reflection_hour": 21,
    },
    "email": {
        "contacts": {},                  # name -> address, e.g. mentor: someone@college.edu
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


@lru_cache(maxsize=1)
def settings() -> dict[str, Any]:
    load_dotenv(ROOT / ".env")
    path = Path(os.environ.get("TOOLSBOT_CONFIG", ROOT / "toolsbot.yaml"))
    user = {}
    if path.exists():
        user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = _merge(DEFAULTS, user)
    ids = os.environ.get("APPROVER_SLACK_IDS", "")
    if ids.strip():
        cfg["approvals"]["approver_slack_ids"] = [i.strip() for i in ids.split(",") if i.strip()]
    if os.environ.get("TOOLSBOT_PROVIDER"):
        cfg["llm"]["provider"] = os.environ["TOOLSBOT_PROVIDER"]
    for section, key in (("project_mode", "projects_dir"), ("knowledge", "folder")):
        p = Path(os.path.expanduser(str(cfg[section][key])))
        cfg[section][key] = str(p if p.is_absolute() else (ROOT / p).resolve())
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return cfg


def env(name: str, default: str = "") -> str:
    settings()  # make sure .env is loaded
    return os.environ.get(name, default)
