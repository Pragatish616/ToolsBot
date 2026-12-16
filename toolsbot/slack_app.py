"""Slack front end (Socket Mode: no public URL needed)."""
from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from . import db
from .agent import runner
from .config import env, settings
from .detector.model import REPORT_PATH
from .knowledge import rag
from .llm import providers
from .memory import mag
from .thermal.guard import guard
from .ui import approvers, sink

log = logging.getLogger("toolsbot.slack")
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="task")

HELP = """*ToolsBot commands*
• `/toolsbot status`: brain, GPU temperature, thermal mode, waiting approvals
• `/toolsbot ask <question>`: answer from project knowledge and memory
• `/toolsbot do <request>`: run a request as if you had @mentioned me
• `/toolsbot tasks`: recent tasks · `/toolsbot why <task id>`: what I did and why
• `/toolsbot memory`: what I remember · `/toolsbot remember <fact>` · `/toolsbot forget <F id or text>`
• `/toolsbot commits`: commits and merges I made
• `/toolsbot reflect`: write today's reflection now
• `/toolsbot brain ollama|claude|openai`: switch the model (approver only)
• `/toolsbot reindex`: rebuild the knowledge index (approver only)
• `/toolsbot detector`: task detector scores
Mention me (`@ToolsBot`) or just talk: I notice tasks in channels I'm in and ask before changing anything."""


def create_app() -> App:
    app = App(token=env("SLACK_BOT_TOKEN"), signing_secret=env("SLACK_SIGNING_SECRET") or None)
    bot_user = app.client.auth_test()["user_id"]
    channels = set(settings()["listening"]["channels"])

    def submit(fn, *a) -> None:
        fut = pool.submit(fn, *a)
        fut.add_done_callback(lambda f: f.exception() and log.error("background job failed: %s", f.exception()))

    def strip_mention(text: str) -> str:
        return re.sub(rf"<@{bot_user}>\s*", "", text or "").strip()

    @app.event("app_mention")
    def on_mention(event, logger):  # noqa: ARG001
        if event.get("bot_id"):
            return
        submit(runner.start, strip_mention(event.get("text", "")), event["user"], event["channel"],
               event.get("thread_ts") or event["ts"], True, event["ts"])

    @app.event("message")
    def on_message(event, logger):  # noqa: ARG001
        if event.get("bot_id") or event.get("subtype") or not event.get("user"):
            return
        text = event.get("text", "")
        if f"<@{bot_user}>" in text:
            return  # handled by app_mention
        is_dm = event.get("channel_type") == "im"
        if not is_dm and channels and event["channel"] not in channels:
            return
        submit(runner.start, text, event["user"], event["channel"],
               event.get("thread_ts") or event["ts"], is_dm, event["ts"])

    def on_tap(body, decision: str) -> None:
        tid, _, step = body["actions"][0]["value"].partition("|")
        user = body["user"]["id"]
        err = runner.resume(tid, decision, user, step)
        if err:
            ch = body.get("channel", {}).get("id")
            if ch:
                app.client.chat_postEphemeral(channel=ch, user=user, text=err)

    @app.action("tb_approve")
    def approve(ack, body):
        ack()
        submit(on_tap, body, "approve")

    @app.action("tb_reject")
    def reject(ack, body):
        ack()
        submit(on_tap, body, "reject")

    @app.command("/toolsbot")
    def command(ack, command, respond):
        ack()
        submit(handle_command, command, respond)

    @app.event("app_home_opened")
    def home(event, client):
        st = guard().status()
        client.views_publish(user_id=event["user"], view={"type": "home", "blocks": [
            {"type": "header", "text": {"type": "plain_text", "text": "ToolsBot"}},
            {"type": "section", "text": {"type": "mrkdwn", "text": HELP}},
            {"type": "context", "elements": [{"type": "mrkdwn", "text":
                f"Brain: {providers.provider()} · {providers.model_name()} · GPU {_temp(st)} · mode {st['mode']}"}]},
        ]})

    # thermal alerts go to the approvers' DMs
    def on_thermal(old: str, new: str, gpu: dict | None) -> None:
        t = gpu["temp_c"] if gpu and gpu.get("temp_c") is not None else "unreadable"
        icon = {"normal": ":white_check_mark:", "cooldown": ":thermometer:", "paused": ":fire:"}[new]
        msg = f"{icon} Thermal guard: GPU {t}°C, mode *{old} → {new}*."
        for u in approvers():
            sink().dm(u, msg)
    guard().on_change(on_thermal)
    return app


def _temp(st: dict) -> str:
    gpu = st.get("gpu") or {}
    return f"{gpu['temp_c']:.0f}°C" if gpu.get("temp_c") is not None else "n/a"


def handle_command(command: dict, respond) -> None:
    user = command["user_id"]
    raw = (command.get("text") or "").strip()
    sub, _, arg = raw.partition(" ")
    sub, arg = sub.lower(), arg.strip()
    is_approver = not approvers() or user in approvers()
    try:
        if sub in ("", "help"):
            respond(HELP)
        elif sub == "status":
            st, h = guard().status(), providers.health()
            waiting = runner.pending()
            gpu = st.get("gpu") or {}
            kn = rag.index().stats()
            counts = mag.listing(1)["counts"]
            respond(
                f"*Brain:* {h['active']} · `{h['model']}` (Ollama {'up' if h['ollama'].get('running') else 'down'})\n"
                f"*GPU:* {_temp(st)} · {gpu.get('util_pct', 'n/a')}% busy · "
                f"{gpu.get('mem_used_mb', 0):.0f}/{gpu.get('mem_total_mb', 0):.0f} MB · peak {st['peak_c']:.0f}°C\n"
                f"*Thermal mode:* {st['mode']} (cool-down {st['limits']['cooldown_at_c']}°C, pause "
                f"{st['limits']['pause_at_c']}°C, resume below {st['limits']['resume_below_c']}°C)\n"
                f"*Knowledge:* {kn['chunks']} chunks from {kn['files']} files ({kn['mode']})\n"
                f"*Memory:* {counts['facts']} facts · {counts['episodes']} episodes · {counts['reflections']} reflections\n"
                f"*Waiting for approval:* " + (", ".join(f"`{t['id']}` {t['summary']}" for t in waiting) or "nothing"))
        elif sub in ("ask", "do"):
            if not arg:
                respond(f"Usage: `/toolsbot {sub} <text>`")
                return
            respond(f":hourglass_flowing_sand: On it: _{arg}_")
            runner.start(arg, user, command["channel_id"], None, True)
        elif sub == "tasks":
            rows = [t for t in db.recent_tasks(12) if t["status"] != "ignored"]
            respond("\n".join(f"`{t['id']}` {time.strftime('%d %b %H:%M', time.localtime(t['created']))} "
                              f"*{t['status']}* {t['intent'] or ''}: {t['text'][:70]}" for t in rows) or "No tasks yet.")
        elif sub == "why":
            t = db.get_task(arg.upper())
            if not t:
                respond("Give me a task id, e.g. `/toolsbot why T1A2B3C4`.")
            else:
                import json
                trace = "\n".join(json.loads(t["trace"] or "[]"))
                respond(f"*Task `{t['id']}`* ({t['status']}): {t['text']}\n```{trace or 'no steps recorded'}```"
                        + (f"\n*Result:* {t['result'][:800]}" if t.get("result") else ""))
        elif sub == "memory":
            m = mag.listing()
            facts = "\n".join(f"`F{f['id']}` {f['text']}" for f in m["facts"]) or "_none yet_"
            eps = "\n".join(f"`E{e['id']}` {' '.join(e['summary'].split())[:110]}"
                            for e in m["episodes"][:8]) or "_none yet_"
            refl = "\n".join(f"*{r['day']}:* {r['text'][:300]}" for r in m["reflections"]) or "_none yet_"
            respond(f"*Facts ({m['counts']['facts']})*\n{facts}\n\n*Recent episodes ({m['counts']['episodes']})*\n"
                    f"{eps}\n\n*Reflections*\n{refl}")
        elif sub == "remember":
            runner.start("remember that " + arg, user, command["channel_id"], None, True)
        elif sub == "forget":
            if not is_approver:
                respond("Only the approver can delete memories.")
                return
            removed = mag.forget(arg)
            respond("Forgot:\n" + "\n".join(removed) if removed else f"Nothing in memory matched `{arg}`.")
        elif sub == "commits":
            rows = mag.commits()
            respond("\n".join(f"`{(c.get('sha') or '')[:7]}` {c['summary']}" for c in rows) or "No commits yet.")
        elif sub == "reflect":
            text = mag.reflect()
            respond(f"*Today's reflection:* {text}" if text else "Nothing happened today to reflect on.")
        elif sub == "brain":
            if not is_approver:
                respond("Only the approver can switch the brain.")
                return
            if arg not in providers.PROVIDERS:
                respond(f"Current brain: *{providers.provider()}* (`{providers.model_name()}`). "
                        f"Options: {', '.join(providers.PROVIDERS)}")
                return
            h = providers.health()
            if arg == "claude" and not h["claude_key"]:
                respond("Add `ANTHROPIC_API_KEY` to `.env` first.")
                return
            if arg == "openai" and not h["openai_key"]:
                respond("Add `OPENAI_API_KEY` to `.env` first.")
                return
            providers.set_provider(arg)
            respond(f":brain: Brain switched to *{arg}* (`{providers.model_name(arg)}`).")
        elif sub == "reindex":
            if not is_approver:
                respond("Only the approver can rebuild the index.")
                return
            st = rag.index().build(force=True)
            respond(f"Indexed {st['chunks']} chunks from {st['files']} files ({st['mode']}).")
        elif sub == "detector":
            import json
            if not REPORT_PATH.exists():
                respond("Run `python -m toolsbot train` first.")
                return
            r = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
            lines = [f"*{n}*: held-out macro-F1 {m['heldout']['macro_f1']:.3f}, accuracy {m['heldout']['accuracy']:.3f}"
                     for n, m in r["models"].items()]
            respond(f"Task detector (selected: *{r['selected']}*, {r['train_size']} training messages, "
                    f"{r['heldout_size']} hand-written test messages)\n" + "\n".join(lines))
        else:
            respond(f"Unknown command `{sub}`.\n{HELP}")
    except Exception as e:  # noqa: BLE001
        log.exception("command failed")
        respond(f":x: {e}")


def reflection_loop() -> None:
    cfg = settings()["memory"]
    done_day = None
    while True:
        time.sleep(300)
        now = time.localtime()
        day = time.strftime("%Y-%m-%d", now)
        if cfg["daily_reflection"] and now.tm_hour >= cfg["reflection_hour"] and done_day != day:
            try:
                mag.reflect(day)
            except Exception:  # noqa: BLE001
                log.exception("reflection failed")
            done_day = day


def run() -> None:
    if not env("SLACK_BOT_TOKEN") or not env("SLACK_APP_TOKEN"):
        raise SystemExit("Set SLACK_BOT_TOKEN and SLACK_APP_TOKEN in .env (see README Quickstart).")
    guard().start()
    rag.index()
    app = create_app()
    threading.Thread(target=reflection_loop, daemon=True, name="reflection").start()
    for u in approvers():
        sink().dm(u, f":wave: ToolsBot is online. Brain: *{providers.provider()}* (`{providers.model_name()}`). "
                     "Approval cards will reach you here and in channel threads.")
    log.info("ToolsBot is running (Socket Mode)")
    SocketModeHandler(app, env("SLACK_APP_TOKEN")).start()
