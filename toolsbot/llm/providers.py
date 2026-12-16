"""One interface over three brains: local Ollama (default), Claude, OpenAI.

Every call passes through the thermal guard first. Structured output is
requested with a JSON schema so tool arguments come back as valid JSON.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any, Callable

import httpx

from .. import db
from ..config import env, settings
from ..thermal.guard import COOLDOWN, guard

log = logging.getLogger("toolsbot.llm")
_lock = threading.Lock()          # one model call at a time keeps the GPU cool

PROVIDERS = ("ollama", "claude", "openai")


class LLMError(RuntimeError):
    pass


def provider() -> str:
    p = db.get_setting("brain") or settings()["llm"]["provider"]
    return p if p in PROVIDERS else "ollama"


def set_provider(p: str) -> None:
    if p not in PROVIDERS:
        raise ValueError(f"brain must be one of {', '.join(PROVIDERS)}")
    db.set_setting("brain", p)


def model_name(p: str | None = None) -> str:
    cfg = settings()["llm"]
    p = p or provider()
    return {"ollama": cfg["model"], "claude": cfg["claude_model"], "openai": cfg["openai_model"]}[p]


def extract_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    raise LLMError("model did not return valid JSON")


# ---- providers ---------------------------------------------------------------

def _ollama(messages: list[dict], schema: dict | None, think: bool, max_tokens: int, ctx: int) -> str:
    cfg = settings()["llm"]
    body: dict[str, Any] = {
        "model": cfg["model"],
        "messages": messages,
        "stream": False,
        "think": think,
        "keep_alive": "10m",
        "options": {"num_ctx": ctx, "temperature": 0.2, "num_predict": max_tokens},
    }
    if schema:
        body["format"] = schema
    url = cfg["ollama_url"].rstrip("/") + "/api/chat"
    with httpx.Client(timeout=cfg["timeout_seconds"]) as client:
        r = client.post(url, json=body)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = client.post(url, json=body)
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        return r.json()["message"]["content"]


def _claude(messages: list[dict], system: str, schema: dict | None, max_tokens: int, effort: str) -> str:
    import anthropic

    client = anthropic.Anthropic()
    output_config: dict[str, Any] = {"effort": effort}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    kwargs: dict[str, Any] = {"system": system} if system else {}
    resp = client.beta.messages.create(
        model=settings()["llm"]["claude_model"],
        max_tokens=max_tokens,
        messages=messages,
        output_config=output_config,
        betas=["server-side-fallback-2026-07-01"],   # retry on a fallback model if Claude declines
        fallbacks="default",
        **kwargs,
    )
    if resp.stop_reason == "refusal":
        raise LLMError("Claude declined this request")
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


def _openai(messages: list[dict], system: str, schema: dict | None, max_tokens: int) -> str:
    from openai import OpenAI

    client = OpenAI()
    msgs = ([{"role": "system", "content": system}] if system else []) + messages
    kwargs: dict[str, Any] = {"model": settings()["llm"]["openai_model"], "messages": msgs,
                              "max_completion_tokens": max_tokens}
    if schema:
        kwargs["response_format"] = {"type": "json_schema",
                                     "json_schema": {"name": "output", "schema": schema, "strict": True}}
    resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


# ---- public API ------------------------------------------------------------------

def complete(
    prompt: str | list[dict],
    *,
    system: str = "",
    schema: dict | None = None,
    think: bool = False,
    max_tokens: int = 1500,
    progress: Callable[[str], None] | None = None,
) -> Any:
    """Run one model call. Returns a dict when schema is given, else text."""
    messages = [{"role": "user", "content": prompt}] if isinstance(prompt, str) else prompt
    p = provider()
    cfg = settings()["llm"]
    with _lock:
        mode = guard().before_model_call(progress)
        ctx = cfg["context_tokens"]
        if mode == COOLDOWN:
            think, ctx = False, min(ctx, 8192)
        if cfg["thinking"] == "off":
            think = False
        elif cfg["thinking"] == "on":
            think = mode != COOLDOWN
        t0 = time.time()
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                if p == "ollama":
                    msgs = ([{"role": "system", "content": system}] if system else []) + messages
                    text = _ollama(msgs, schema, think, max_tokens, ctx)
                    if think and not text.strip():      # all tokens went to thinking: answer directly
                        text = _ollama(msgs, schema, False, max_tokens, ctx)
                elif p == "claude":
                    if not env("ANTHROPIC_API_KEY"):
                        raise LLMError("ANTHROPIC_API_KEY is not set in .env")
                    text = _claude(messages, system, schema, max_tokens, "medium" if think else "low")
                else:
                    if not env("OPENAI_API_KEY"):
                        raise LLMError("OPENAI_API_KEY is not set in .env")
                    text = _openai(messages, system, schema, max_tokens)
                log.info("llm %s call took %.1fs", p, time.time() - t0)
                return extract_json(text) if schema else text.strip()
            except httpx.ConnectError as e:
                raise LLMError("Ollama is not running. Start it with `ollama serve`.") from e
            except LLMError as e:
                last_err = e
                if "JSON" not in str(e):
                    raise
            except Exception as e:  # noqa: BLE001 - surface provider errors cleanly
                last_err = e
                if attempt:
                    break
        raise LLMError(f"{p} call failed: {last_err}")


def embed(texts: list[str]) -> list[list[float]] | None:
    """Embeddings from the local embedding model, or None if it is unavailable."""
    if not texts:
        return []
    cfg = settings()
    url = cfg["llm"]["ollama_url"].rstrip("/") + "/api/embed"
    try:
        out: list[list[float]] = []
        with httpx.Client(timeout=120) as client:
            for i in range(0, len(texts), 16):
                r = client.post(url, json={"model": cfg["knowledge"]["embedding_model"],
                                           "input": [t[:4000] for t in texts[i:i + 16]], "keep_alive": "10m"})
                if r.status_code >= 400:
                    return None
                out.extend(r.json()["embeddings"])
        return out
    except Exception:  # noqa: BLE001
        return None


def health() -> dict:
    """Which brains are usable right now."""
    cfg = settings()["llm"]
    info: dict[str, Any] = {"active": provider(), "model": model_name()}
    try:
        r = httpx.get(cfg["ollama_url"].rstrip("/") + "/api/tags", timeout=3)
        names = [m["name"] for m in r.json().get("models", [])]
        info["ollama"] = {"running": True, "models": names,
                          "main_ready": any(n.startswith(cfg["model"]) for n in names),
                          "embed_ready": any(n.startswith(settings()["knowledge"]["embedding_model"]) for n in names)}
    except Exception:  # noqa: BLE001
        info["ollama"] = {"running": False}
    info["claude_key"] = bool(env("ANTHROPIC_API_KEY"))
    info["openai_key"] = bool(env("OPENAI_API_KEY"))
    return info
