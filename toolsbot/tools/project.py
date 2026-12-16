"""Base prototype generator.

The model chooses the project details (name, entity, fields) and this module
renders a fixed, tested structure: FastAPI + SQLite API, an HTML page, pytest
tests, Dockerfile, docker-compose, a Dev Container and agent instructions.
A fixed structure keeps a small local model from producing broken projects.
"""
from __future__ import annotations

import json
import keyword
import pprint
import re
from pathlib import Path

from ..config import settings

TYPES = {"str": ("str", "TEXT"), "int": ("int", "INTEGER"), "float": ("float", "REAL"),
         "bool": ("bool", "INTEGER"), "date": ("str", "TEXT")}

# Exact pins: a known-good set, so builds never depend on the resolver or a slow index.
REQUIREMENTS = [
    ("fastapi", "==0.168.1", "web framework for the API"),
    ("uvicorn[standard]", "==0.58.0", "ASGI server that runs the app"),
    ("uvloop", '==0.24.0 ; sys_platform != "win32"', "fast event loop for uvicorn inside the Linux container"),
    ("httpx", "==0.29.0", "HTTP client used by the test client"),
    ("pytest", "==9.2.0", "test runner"),
    ("ruff", "==0.17.7", "linter that finds bugs and style issues"),
]


def slugify(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return s[:60] or "project"


def _ident(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    if not s or s[0].isdigit():
        s = "f_" + s
    if keyword.iskeyword(s) or s in {"id", "q"}:
        s += "_"
    return s


def normalize_spec(spec: dict, fallback_name: str = "project") -> dict:
    """Make whatever the model returned safe to render."""
    name = slugify(spec.get("project_name") or fallback_name)
    entity = _ident(spec.get("entity") or "item").rstrip("s") or "item"
    plural = _ident(spec.get("entity_plural") or entity + "s")
    if plural == entity:
        plural = entity + "s"
    fields, seen = [], set()
    for f in spec.get("fields") or []:
        fname = _ident(str(f.get("name", "")))
        ftype = str(f.get("type", "str")).lower()
        ftype = ftype if ftype in TYPES else "str"
        if fname and fname not in seen and len(fields) < 8:
            seen.add(fname)
            fields.append({"name": fname, "type": ftype})
    if not fields:
        fields = [{"name": "title", "type": "str"}, {"name": "description", "type": "str"}]
    if fields[0]["type"] != "str":
        fields.insert(0, {"name": "title" if "title" not in seen else "label", "type": "str"})
    samples = []
    raw_fields = [_ident(str(f.get("name", ""))) for f in spec.get("fields") or []]
    for row in (spec.get("sample_rows") or [])[:5]:
        if isinstance(row, dict):
            samples.append({f["name"]: row.get(f["name"]) for f in fields})
        elif isinstance(row, (list, str)):
            values = [v.strip() for v in row.split("|")] if isinstance(row, str) else row
            by_name = dict(zip(raw_fields, values))
            samples.append({f["name"]: by_name.get(f["name"]) for f in fields})
    return {
        "project_name": name,
        "title": (spec.get("title") or name.replace("-", " ").title())[:80],
        "description": (spec.get("description") or f"Base prototype for {name}.")[:400],
        "entity": entity, "entity_plural": plural, "fields": fields, "sample_rows": samples,
    }


def _py(value) -> str:
    """A Python literal (True/False/None), wrapped to fit the line length."""
    return pprint.pformat(value, width=100, sort_dicts=False)


def _sample_value(f: dict, i: int):
    t, n = f["type"], f["name"]
    if t == "int":
        return 10 * (i + 1)
    if t == "float":
        return round(1.5 * (i + 1), 1)
    if t == "bool":
        return i % 2 == 0
    if t == "date":
        return f"2026-12-{18 + i:02d}"
    return f"Sample {n.replace('_', ' ')} {i + 1}"


def _coerce(f: dict, v, i: int):
    try:
        if v is None:
            return _sample_value(f, i)
        if f["type"] == "int":
            return int(v)
        if f["type"] == "float":
            return float(v)
        if f["type"] == "bool":
            if isinstance(v, str):
                return v.strip().lower() in ("true", "yes", "y", "1", "free")
            return bool(v)
        return str(v)
    except (TypeError, ValueError):
        return _sample_value(f, i)


def render(spec: dict, repo_url: str = "") -> dict[str, str]:
    s = spec
    E = s["entity"].title().replace("_", "")
    ent, plural, fields = s["entity"], s["entity_plural"], s["fields"]
    samples = s["sample_rows"] or [{} for _ in range(3)]
    samples = [{f["name"]: _coerce(f, row.get(f["name"]), i) for f in fields} for i, row in enumerate(samples)]
    model_lines = "\n".join(f"    {f['name']}: {TYPES[f['type']][0]}" for f in fields)
    first = fields[0]["name"]
    cols_sql = ", ".join(f"{f['name']} {TYPES[f['type']][1]}" for f in fields)
    names = [f["name"] for f in fields]
    example_payload = {f["name"]: _sample_value(f, 7) for f in fields}
    updated_payload = dict(example_payload, **{first: "Updated " + str(example_payload[first])})

    files: dict[str, str] = {}
    files["app/__init__.py"] = ""
    files["app/db.py"] = f'''"""SQLite storage for {plural}."""
import os
import sqlite3
from pathlib import Path

FIELDS = {names!r}
BOOL_FIELDS = {[f["name"] for f in fields if f["type"] == "bool"]!r}
SAMPLES = {_py(samples)}


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH", "data/app.db"))


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with connect() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS {plural} (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols_sql})")
        if conn.execute("SELECT COUNT(*) FROM {plural}").fetchone()[0] == 0:
            for row in SAMPLES:
                create(row, conn)


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    for f in BOOL_FIELDS:
        d[f] = bool(d[f])
    return d


def list_all(q: str | None = None) -> list[dict]:
    with connect() as conn:
        if q:
            rows = conn.execute("SELECT * FROM {plural} WHERE {first} LIKE ? ORDER BY id", (f"%{{q}}%",))
        else:
            rows = conn.execute("SELECT * FROM {plural} ORDER BY id")
        return [_row(r) for r in rows.fetchall()]


def get(item_id: int) -> dict | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM {plural} WHERE id = ?", (item_id,)).fetchone()
        return _row(r) if r else None


def create(data: dict, conn: sqlite3.Connection | None = None) -> dict:
    own = conn is None
    conn = conn or connect()
    try:
        cur = conn.execute(
            f"INSERT INTO {plural} ({{', '.join(FIELDS)}}) VALUES ({{', '.join('?' for _ in FIELDS)}})",
            [data.get(f) for f in FIELDS],
        )
        conn.commit()
        return {{"id": cur.lastrowid, **{{f: data.get(f) for f in FIELDS}}}}
    finally:
        if own:
            conn.close()


def update(item_id: int, data: dict) -> dict | None:
    with connect() as conn:
        cur = conn.execute(
            f"UPDATE {plural} SET {{', '.join(f + ' = ?' for f in FIELDS)}} WHERE id = ?",
            [data.get(f) for f in FIELDS] + [item_id],
        )
        if cur.rowcount == 0:
            return None
    return get(item_id)


def delete(item_id: int) -> bool:
    with connect() as conn:
        return conn.execute("DELETE FROM {plural} WHERE id = ?", (item_id,)).rowcount > 0
'''
    files["app/main.py"] = f'''"""{s["title"]} - {s["description"]}"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import db

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    yield


app = FastAPI(title={s["title"]!r}, description={s["description"]!r}, version="0.1.0", lifespan=lifespan)


class {E}In(BaseModel):
{model_lines}


class {E}({E}In):
    id: int


@app.get("/health")
def health() -> dict:
    return {{"status": "ok", "service": {s["project_name"]!r}}}


@app.get("/api/{plural}", response_model=list[{E}])
def list_{plural}(q: str | None = None):
    return db.list_all(q)


@app.get("/api/{plural}/{{item_id}}", response_model={E})
def get_{ent}(item_id: int):
    item = db.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="{ent} not found")
    return item


@app.post("/api/{plural}", response_model={E}, status_code=201)
def create_{ent}(payload: {E}In):
    return db.create(payload.model_dump())


@app.put("/api/{plural}/{{item_id}}", response_model={E})
def update_{ent}(item_id: int, payload: {E}In):
    item = db.update(item_id, payload.model_dump())
    if item is None:
        raise HTTPException(status_code=404, detail="{ent} not found")
    return item


@app.delete("/api/{plural}/{{item_id}}", status_code=204)
def delete_{ent}(item_id: int):
    if not db.delete(item_id):
        raise HTTPException(status_code=404, detail="{ent} not found")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")
'''
    inputs = "\n".join(
        f'      <label>{f["name"].replace("_", " ").title()}'
        f'<input name="{f["name"]}" type="{ {"int": "number", "float": "number", "bool": "checkbox", "date": "date"}.get(f["type"], "text")}"'
        f'{" step=\"any\"" if f["type"] == "float" else ""}{"" if f["type"] == "bool" else " required"}></label>'
        for f in fields)
    js_fields = json.dumps(fields)
    files["app/static/index.html"] = f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{s["title"]}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #1d1d1f; }}
    header p {{ color: #555; }}
    form {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: .6rem; margin: 1.5rem 0;
           padding: 1rem; border: 1px solid #ddd; border-radius: 10px; }}
    label {{ display: flex; flex-direction: column; font-size: .85rem; gap: .25rem; }}
    input {{ padding: .45rem; border: 1px solid #ccc; border-radius: 6px; }}
    button {{ padding: .55rem 1rem; border: 0; border-radius: 6px; background: #2f6fed; color: white; cursor: pointer; }}
    .card {{ border: 1px solid #e3e3e3; border-radius: 10px; padding: .8rem 1rem; margin: .5rem 0;
             display: flex; justify-content: space-between; gap: 1rem; }}
    .card small {{ color: #666; }}
    .del {{ background: #d9534f; }}
  </style>
</head>
<body>
  <header>
    <h1>{s["title"]}</h1>
    <p>{s["description"]}</p>
  </header>
  <form id="create">
{inputs}
    <button type="submit">Add {ent.replace("_", " ")}</button>
  </form>
  <input id="search" placeholder="Search by {first.replace("_", " ")}..." style="width:100%;padding:.5rem;">
  <section id="list"></section>
  <script>
    const FIELDS = {js_fields};
    const API = "/api/{plural}";
    const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
    async function load(q = "") {{
      const res = await fetch(API + (q ? "?q=" + encodeURIComponent(q) : ""));
      const items = await res.json();
      document.getElementById("list").innerHTML = items.map(it => `
        <div class="card"><div><strong>${{esc(it[FIELDS[0].name])}}</strong><br>
        <small>${{FIELDS.slice(1).map(f => esc(f.name.replace(/_/g, " ")) + ": " + esc(it[f.name])).join(" · ")}}</small></div>
        <button class="del" onclick="del(${{it.id}})">Delete</button></div>`).join("") || "<p>Nothing yet.</p>";
    }}
    async function del(id) {{ await fetch(`${{API}}/${{id}}`, {{method: "DELETE"}}); load(); }}
    document.getElementById("create").addEventListener("submit", async e => {{
      e.preventDefault();
      const fd = new FormData(e.target), body = {{}};
      for (const f of FIELDS) {{
        const el = e.target.elements[f.name];
        body[f.name] = f.type === "bool" ? el.checked : (f.type === "int" ? parseInt(el.value) :
                       f.type === "float" ? parseFloat(el.value) : fd.get(f.name));
      }}
      await fetch(API, {{method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(body)}});
      e.target.reset(); load();
    }});
    document.getElementById("search").addEventListener("input", e => load(e.target.value));
    load();
  </script>
</body>
</html>
'''
    files["tests/__init__.py"] = ""
    files["tests/conftest.py"] = '''import os
import tempfile

import pytest

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
'''
    files["tests/test_api.py"] = f'''PAYLOAD = {_py(example_payload)}
UPDATED = {_py(updated_payload)}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_sample_data_is_seeded(client):
    r = client.get("/api/{plural}")
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_create_get_update_delete(client):
    created = client.post("/api/{plural}", json=PAYLOAD)
    assert created.status_code == 201
    item_id = created.json()["id"]
    assert client.get(f"/api/{plural}/{{item_id}}").json()["{first}"] == PAYLOAD["{first}"]
    updated = client.put(f"/api/{plural}/{{item_id}}", json=UPDATED)
    assert updated.json()["{first}"] == UPDATED["{first}"]
    assert client.delete(f"/api/{plural}/{{item_id}}").status_code == 204
    assert client.get(f"/api/{plural}/{{item_id}}").status_code == 404


def test_search(client):
    client.post("/api/{plural}", json=PAYLOAD)
    r = client.get("/api/{plural}", params={{"q": str(PAYLOAD["{first}"])[:6]}})
    assert any(i["{first}"] == PAYLOAD["{first}"] for i in r.json())


def test_validation_error(client):
    assert client.post("/api/{plural}", json={{}}).status_code == 422


def test_home_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "<html" in r.text
'''
    files["requirements.txt"] = "\n".join(f"{p}{v}  # {why}" for p, v, why in REQUIREMENTS) + "\n"
    files["pyproject.toml"] = f'''[project]
name = "{s["project_name"]}"
version = "0.1.0"
description = "{s["description"].replace('"', "'")}"
requires-python = ">=3.11"

[tool.pytest.ini_options]
testpaths = ["tests"]

[tool.ruff]
line-length = 110
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "W", "B", "UP", "I"]
ignore = ["E501"]
'''
    files["Dockerfile"] = '''FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
# Install from the bundled wheels/ folder when it is complete (offline), otherwise from PyPI.
RUN --mount=type=bind,source=wheels,target=/wheels \\
    pip install --no-index --find-links /wheels -r requirements.txt 2>/dev/null \\
    || pip install --retries 10 --timeout 60 --find-links /wheels -r requirements.txt
COPY pyproject.toml ./
COPY app/ app/
COPY tests/ tests/
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
'''
    files["docker-compose.yml"] = f'''services:
  app:
    build: .
    image: toolsbot/{s["project_name"]}:dev
    ports:
      - "8000:8000"
    volumes:
      - ./app:/app/app
      - ./data:/app/data
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
'''
    files[".dockerignore"] = ".git\n.venv\n__pycache__\n*.pyc\ndata/\n.pytest_cache\n.ruff_cache\n"
    files[".gitignore"] = ".venv/\n__pycache__/\n*.pyc\ndata/\n.pytest_cache/\n.ruff_cache/\n.env\nwheels/*.whl\n"
    files["wheels/README.md"] = ("Optional pre-downloaded wheels for the Docker build.\n\n"
                                 "ToolsBot fills this folder so the image builds offline. When it is empty, "
                                 "`docker build` installs from PyPI instead. The `.whl` files are not committed.\n")
    files[".devcontainer/devcontainer.json"] = json.dumps({
        "name": s["title"],
        "dockerComposeFile": "../docker-compose.yml",
        "service": "app",
        "workspaceFolder": "/app",
        "forwardPorts": [8000],
        "customizations": {"vscode": {"extensions": [
            "ms-python.python", "charliermarsh.ruff", "ms-azuretools.vscode-docker", "humao.rest-client"]}},
        "postCreateCommand": "pip install -r requirements.txt",
    }, indent=2) + "\n"
    files[".vscode/extensions.json"] = json.dumps({"recommendations": [
        "ms-python.python", "charliermarsh.ruff", "ms-azuretools.vscode-docker",
        "ms-vscode-remote.remote-containers"]}, indent=2) + "\n"
    files["api.http"] = f'''### Health
GET http://localhost:8000/health

### List {plural}
GET http://localhost:8000/api/{plural}

### Create
POST http://localhost:8000/api/{plural}
Content-Type: application/json

{json.dumps(example_payload, indent=2)}
'''
    field_rows = "\n".join(f"| `{f['name']}` | {f['type']} |" for f in fields)
    files["README.md"] = f'''# {s["title"]}

{s["description"]}

Base prototype generated by ToolsBot: a FastAPI + SQLite API, a web page, tests, and a Docker
development environment.

## Run it

```bash
docker compose up --build
```

Open http://localhost:8000 for the web page and http://localhost:8000/docs for the interactive API docs.

Without Docker:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## Test and lint

```bash
docker compose run --rm app pytest -q
docker compose run --rm app ruff check .
```

## Data model: `{ent}`

| Field | Type |
|---|---|
{field_rows}

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/api/{plural}?q=` | List, with optional search |
| GET | `/api/{plural}/{{id}}` | Get one |
| POST | `/api/{plural}` | Create |
| PUT | `/api/{plural}/{{id}}` | Update |
| DELETE | `/api/{plural}/{{id}}` | Delete |

## Project structure

```
app/            FastAPI app, SQLite storage, static web page
tests/          pytest tests
.devcontainer/  VS Code Dev Container
Dockerfile      Image with every dependency installed
```
{f"{chr(10)}Repository: {repo_url}{chr(10)}" if repo_url else ""}'''
    files["AGENTS.md"] = f'''# Notes for coding agents

Project: {s["title"]}. {s["description"]}

- Stack: Python 3.12, FastAPI, SQLite (`app/db.py`), plain HTML/JS (`app/static/index.html`).
- Run tests with `docker compose run --rm app pytest -q` before proposing a change.
- Lint with `ruff check .`. Keep functions small; add a test for every new endpoint.
- The main entity is `{ent}` with fields: {", ".join(names)}.
'''
    files[f".claude/skills/{s['project_name']}-dev/SKILL.md"] = f'''---
name: {s["project_name"]}-dev
description: Run, test and extend the {s["title"]} prototype (FastAPI + SQLite in Docker). Use when changing endpoints, the data model or the web page.
---

1. Start the stack: `docker compose up --build -d`, then check `curl localhost:8000/health`.
2. Data model lives in `app/main.py` (`{E}In`) and `app/db.py` (`FIELDS`). Change both together.
3. Add or update tests in `tests/test_api.py`, run `docker compose run --rm app pytest -q`.
4. Run `docker compose run --rm app ruff check .` and fix what it reports.
'''
    return files


def write(spec: dict, repo_url: str = "") -> tuple[Path, dict[str, str]]:
    root = Path(settings()["project_mode"]["projects_dir"]) / spec["project_name"]
    files = render(spec, repo_url)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    (root / "data").mkdir(exist_ok=True)
    return root, files


def tree(files: dict[str, str], name: str) -> str:
    """Pretty folder tree for Slack."""
    paths = sorted(files)
    lines = [f"{name}/"]
    seen_dirs: set[str] = set()
    for p in paths:
        parts = p.split("/")
        for depth in range(len(parts) - 1):
            d = "/".join(parts[: depth + 1])
            if d not in seen_dirs:
                seen_dirs.add(d)
                lines.append("    " * depth + "├── " + parts[depth] + "/")
        lines.append("    " * (len(parts) - 1) + "├── " + parts[-1])
    return "\n".join(lines)
