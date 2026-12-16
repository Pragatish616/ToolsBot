"""python -m toolsbot [run | doctor | train | index | mcp | try "<message>" | approve <task> | reject <task>]"""
from __future__ import annotations

import argparse
import logging
import sys


def main() -> None:
    ap = argparse.ArgumentParser(prog="toolsbot")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("run", help="start the Slack bot")
    sub.add_parser("doctor", help="check that everything is set up")
    t = sub.add_parser("train", help="train and evaluate the task detector")
    t.add_argument("--llm", action="store_true", help="also score a zero-shot LLM baseline")
    sub.add_parser("index", help="rebuild the knowledge index")
    sub.add_parser("mcp", help="run as an MCP server for Claude Code / Codex")
    tr = sub.add_parser("try", help="run one message without Slack (console mode)")
    tr.add_argument("message")
    tr.add_argument("--untagged", action="store_true", help="treat it as a channel message that doesn't tag the bot")
    for name in ("approve", "reject"):
        p = sub.add_parser(name, help=f"{name} a waiting task from the console")
        p.add_argument("task_id")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "slack_bolt", "slack_sdk"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.cmd in (None, "run"):
        from .slack_app import run
        run()
    elif args.cmd == "doctor":
        from .doctor import run as doctor
        sys.exit(doctor())
    elif args.cmd == "train":
        from .detector.model import train
        train(with_llm_baseline=args.llm)
    elif args.cmd == "index":
        from .knowledge.rag import index
        print(index().build(force=True))
    elif args.cmd == "mcp":
        from .mcp_server import run
        run()
    elif args.cmd == "try":
        from . import db
        from .agent import runner
        tid = runner.start(args.message, "console-user", "console", None, not args.untagged)
        t = db.get_task(tid) if tid else None
        print(f"\ntask: {tid}  status: {t['status'] if t else 'not a task'}")
        if t and t["status"] == "waiting_approval":
            print(f"approve with:  python -m toolsbot approve {tid}")
    elif args.cmd in ("approve", "reject"):
        from . import db
        from .agent import runner
        from .ui import approvers
        who = approvers()[0] if approvers() else "console-user"
        err = runner.resume(args.task_id.upper(), "approve" if args.cmd == "approve" else "reject", who)
        print(err or f"task {args.task_id}: {db.get_task(args.task_id.upper())['status']}")


if __name__ == "__main__":
    main()
