"""`python -m toolsbot doctor`: checks every dependency before a demo."""
from __future__ import annotations

from .config import env, settings


def run() -> int:
    ok_all = True

    def line(ok: bool, name: str, detail: str = "", required: bool = True) -> None:
        nonlocal ok_all
        mark = "OK  " if ok else ("FAIL" if required else "skip")
        if not ok and required:
            ok_all = False
        print(f"[{mark}] {name}{': ' + detail if detail else ''}")

    # Slack
    if env("SLACK_BOT_TOKEN") and env("SLACK_APP_TOKEN"):
        try:
            from slack_sdk import WebClient
            a = WebClient(token=env("SLACK_BOT_TOKEN")).auth_test()
            line(True, "Slack", f"bot @{a['user']} in workspace {a['team']}")
        except Exception as e:  # noqa: BLE001
            line(False, "Slack", str(e)[:120])
    else:
        line(False, "Slack", "SLACK_BOT_TOKEN / SLACK_APP_TOKEN missing in .env")
    appr = settings()["approvals"]["approver_slack_ids"]
    line(bool(appr), "Approver", ", ".join(appr) if appr else "set APPROVER_SLACK_IDS in .env (your Slack member ID)")

    # GitHub
    try:
        from .tools import github
        line(True, "GitHub", f"signed in as {github.me()}, repos go to {github.owner()}")
    except Exception as e:  # noqa: BLE001
        line(False, "GitHub", str(e)[:120])

    # Docker
    from .tools import docker
    ok, info = docker.available()
    line(ok, "Docker", info)

    # LLM
    from .llm import providers
    h = providers.health()
    o = h["ollama"]
    line(o.get("running", False), "Ollama", "running" if o.get("running") else "not running: start Ollama")
    if o.get("running"):
        line(o["main_ready"], "Main model", settings()["llm"]["model"] + ("" if o["main_ready"] else " not pulled"))
        line(o["embed_ready"], "Embedding model", settings()["knowledge"]["embedding_model"]
             + ("" if o["embed_ready"] else " not pulled"))
    line(h["claude_key"], "Claude brain", "ANTHROPIC_API_KEY set" if h["claude_key"] else "no key", required=False)
    line(h["openai_key"], "OpenAI brain", "OPENAI_API_KEY set" if h["openai_key"] else "no key", required=False)
    line(True, "Active brain", f"{h['active']} · {h['model']}")

    # Thermal
    from .thermal.guard import guard
    g = guard()
    g.sample()
    st = g.status()
    temp = (st["gpu"] or {}).get("temp_c")
    line(temp is not None, "GPU temperature", f"{temp}°C, mode {st['mode']}" if temp is not None else "nvidia-smi unavailable")

    # Knowledge, memory, detector
    from .knowledge import rag
    s = rag.index().build()
    line(s["chunks"] > 0, "Knowledge", f"{s['chunks']} chunks from {s['files']} files ({s['mode']}) in {s['folder']}")
    from .memory import mag
    c = mag.listing(1)["counts"]
    line(True, "Memory", f"{c['facts']} facts, {c['episodes']} episodes, {c['reflections']} reflections")
    from .detector.model import MODEL_PATH, predict
    intent, conf = predict("can you create a repo called demo-app with a readme")
    line(intent == "create_repo", "Task detector", f"{MODEL_PATH.name} -> {intent} ({conf:.2f})")

    from .tools import gmail
    line(gmail.configured(), "Gmail", "configured" if gmail.configured() else "not set (optional)", required=False)
    print("\nAll required checks passed." if ok_all else "\nFix the FAIL lines above.")
    return 0 if ok_all else 1
