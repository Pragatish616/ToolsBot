"""Memory-augmented generation (MAG).

Three kinds of memory in one SQLite store:
* episodes    - every task the agent ran (repos made, commits, PRs, builds)
* facts       - things a person asked it to remember (saved only after a tap)
* reflections - a short daily summary written by the model

Recall ranks memories by relevance + recency + importance, the scoring used
in Generative Agents (Park et al., 2023), and the top ones go into the prompt.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass

import numpy as np

from .. import db
from ..config import settings
from ..llm.providers import embed


@dataclass
class Memory:
    kind: str
    id: int
    text: str
    ts: float
    importance: float
    score: float = 0.0
    details: dict | None = None


def _vec(text: str) -> bytes | None:
    v = embed([text])
    if not v:
        return None
    a = np.asarray(v[0], dtype=np.float32)
    a /= np.linalg.norm(a) + 1e-9
    return a.tobytes()


# ---- write -----------------------------------------------------------------

def add_episode(task_id: str, kind: str, summary: str, details: dict | None = None, importance: float = 5) -> int:
    vec = _vec(summary)
    with db.connect() as c:
        cur = c.execute(
            "INSERT INTO episodes(ts, task_id, kind, summary, details, importance, embedding) VALUES (?,?,?,?,?,?,?)",
            (time.time(), task_id, kind, summary, json.dumps(details or {}), importance, vec),
        )
        return int(cur.lastrowid)


def add_fact(text: str, source: str, importance: float = 8) -> int:
    vec = _vec(text)
    with db.connect() as c:
        cur = c.execute("INSERT INTO facts(ts, text, source, importance, embedding) VALUES (?,?,?,?,?)",
                        (time.time(), text.strip(), source, importance, vec))
        return int(cur.lastrowid)


def forget(query: str) -> list[str]:
    """Delete facts by id (F3) or by matching text. Returns what was removed."""
    removed: list[str] = []
    with db.connect() as c:
        m = re.fullmatch(r"[Ff]?(\d+)", query.strip())
        rows = (c.execute("SELECT id, text FROM facts WHERE id=?", (int(m.group(1)),)).fetchall() if m else
                c.execute("SELECT id, text FROM facts WHERE text LIKE ?", (f"%{query.strip()}%",)).fetchall())
        for r in rows:
            c.execute("DELETE FROM facts WHERE id=?", (r["id"],))
            removed.append(f"F{r['id']}: {r['text']}")
    return removed


# ---- read ------------------------------------------------------------------

def _all() -> list[tuple[Memory, bytes | None]]:
    out = []
    with db.connect() as c:
        for r in c.execute("SELECT * FROM facts"):
            out.append((Memory("fact", r["id"], r["text"], r["ts"], r["importance"]), r["embedding"]))
        for r in c.execute("SELECT * FROM episodes ORDER BY ts DESC LIMIT 400"):
            out.append((Memory("episode", r["id"], r["summary"], r["ts"], r["importance"],
                               details=json.loads(r["details"] or "{}")), r["embedding"]))
        for r in c.execute("SELECT * FROM reflections ORDER BY ts DESC LIMIT 30"):
            out.append((Memory("reflection", r["id"], f"Daily reflection {r['day']}: {r['text']}", r["ts"], 7),
                        r["embedding"]))
    return out


def _lexical(a: str, b: str) -> float:
    wa, wb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))
    return len(wa & wb) / math.sqrt(len(wa) * len(wb)) if wa and wb else 0.0


def recall(query: str, k: int | None = None) -> list[Memory]:
    cfg = settings()["memory"]
    k = k or cfg["recall_top_k"]
    w = cfg["weights"]
    items = _all()
    if not items:
        return []
    qv = embed([query])
    q = None
    if qv:
        q = np.asarray(qv[0], dtype=np.float32)
        q /= np.linalg.norm(q) + 1e-9
    now = time.time()
    rel, rec, imp = [], [], []
    for m, e in items:
        if q is not None and e:
            rel.append(float(np.frombuffer(e, dtype=np.float32) @ q))
        else:
            rel.append(_lexical(query, m.text))
        rec.append(cfg["recency_decay_per_hour"] ** ((now - m.ts) / 3600))
        imp.append(m.importance / 10)

    def norm(xs: list[float]) -> list[float]:
        lo, hi = min(xs), max(xs)
        return [(x - lo) / (hi - lo) if hi > lo else 0.5 for x in xs]

    rel_n, rec_n, imp_n = norm(rel), norm(rec), norm(imp)
    for i, (m, _) in enumerate(items):
        m.score = w["relevance"] * rel_n[i] + w["recency"] * rec_n[i] + w["importance"] * imp_n[i]
    ranked = sorted((m for m, _ in items), key=lambda m: m.score, reverse=True)
    return ranked[:k]


def format_memories(mems: list[Memory]) -> str:
    lines = []
    for m in mems:
        when = time.strftime("%d %b %H:%M", time.localtime(m.ts))
        tag = {"fact": "F", "episode": "E", "reflection": "R"}[m.kind]
        lines.append(f"[{tag}{m.id}] ({m.kind}, {when}) {m.text}")
    return "\n".join(lines)


def last_repo() -> str | None:
    """Most recent repo the agent worked on, for 'set it up' style follow-ups."""
    with db.connect() as c:
        for r in c.execute("SELECT details FROM episodes ORDER BY ts DESC LIMIT 50"):
            repo = json.loads(r["details"] or "{}").get("repo")
            if repo:
                return repo
    return None


def listing(limit: int = 15) -> dict:
    with db.connect() as c:
        facts = [dict(r) for r in c.execute("SELECT id, ts, text, source FROM facts ORDER BY ts DESC LIMIT ?", (limit,))]
        eps = [dict(r) for r in c.execute("SELECT id, ts, kind, summary FROM episodes ORDER BY ts DESC LIMIT ?", (limit,))]
        refl = [dict(r) for r in c.execute("SELECT id, day, text FROM reflections ORDER BY ts DESC LIMIT 3")]
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("facts", "episodes", "reflections")}
    return {"facts": facts, "episodes": eps, "reflections": refl, "counts": counts}


def commits(limit: int = 20) -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT ts, summary, details FROM episodes WHERE kind IN ('commit','merge') "
                         "ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
    return [{"ts": r["ts"], "summary": r["summary"], **json.loads(r["details"] or "{}")} for r in rows]


# ---- reflection ---------------------------------------------------------------

def reflect(day: str | None = None) -> str | None:
    from ..llm.providers import complete

    day = day or time.strftime("%Y-%m-%d")
    start = time.mktime(time.strptime(day, "%Y-%m-%d"))
    with db.connect() as c:
        eps = c.execute("SELECT summary FROM episodes WHERE ts BETWEEN ? AND ? ORDER BY ts",
                        (start, start + 86400)).fetchall()
    if not eps:
        return None
    log = "\n".join(f"- {r['summary']}" for r in eps)
    text = complete(
        "Write a 3-5 sentence reflection on today's project work for the team's long-term memory. "
        "Say what was done, what is pending and any decision worth remembering. Plain text.\n\n"
        f"Today's log:\n{log}", max_tokens=400)
    vec = _vec(text)
    with db.connect() as c:
        c.execute("DELETE FROM reflections WHERE day=?", (day,))
        c.execute("INSERT INTO reflections(ts, day, text, embedding) VALUES (?,?,?,?)",
                  (time.time(), day, text, vec))
    return text
