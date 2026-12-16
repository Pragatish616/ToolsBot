"""What the agent can do. Each skill has a prepare step (does the safe work and
returns an approval proposal or a reply) and an execute step (runs after the
tap). Model output only fills parameters; tools do the actual work.
"""
from __future__ import annotations

import difflib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

from ..config import settings
from ..llm.providers import LLMError, complete, model_name, provider
from ..memory import mag
from ..tools import docker, github, gmail, project
from ..ui import sink

SYSTEM = (
    "You are ToolsBot, an AI teammate inside a student project team's Slack workspace. You help with "
    "GitHub repos, Docker environments, prototypes and questions about the project. Be accurate and brief. "
    "Use only the knowledge and memory given to you for facts about the project, team or institution; if "
    "they do not contain the answer, say you don't know. Format for Slack: *bold*, `code`, short bullet lists."
)

GENERIC_REPO_WORDS = {"the", "a", "it", "our", "repo", "repository", "project", "this", "that", "new", "my",
                      "github", "with", "for", "and", "readme", "docker", "called", "named"}


# ---- helpers ---------------------------------------------------------------

def say(st: dict, text: str, blocks: list | None = None) -> str:
    return sink().post(st["channel"], text, thread_ts=st.get("thread_ts"), blocks=blocks)


def live(st: dict, first: str) -> Callable[[str], None]:
    ts = say(st, first)

    def upd(text: str) -> None:
        sink().update(st["channel"], ts, text)
    return upd


def brain() -> str:
    return f"{provider()} · {model_name()}"


def ctx_block(st: dict) -> str:
    parts = [f"TODAY: {time.strftime('%A %d %B %Y')}"]
    if st.get("knowledge"):
        parts.append("KNOWLEDGE (project and institution documents):\n" + st["knowledge"])
    if st.get("memories"):
        parts.append("MEMORY (past work, facts, reflections):\n" + st["memories"])
    if len(parts) == 1:
        parts.append("(no knowledge or memory found)")
    return "\n\n".join(parts)


def clean_repo(name: str | None) -> str | None:
    if not name:
        return None
    name = name.strip().strip("`'\".,:;!?")
    if "/" in name:
        name = name.split("/")[-1]
    if name.lower() in GENERIC_REPO_WORDS or len(name) < 2:
        return None
    return project.slugify(name) if name != "ToolsBot" else name


def repo_from_text(text: str) -> str | None:
    m = re.search(r"(?:repo(?:sitory)?|called|named|name it|for)\s+['\"`]?([A-Za-z0-9][\w.-]{1,60})", text, re.I)
    for cand in ([m.group(1)] if m else []) + re.findall(r"\b([a-z0-9]+(?:-[a-z0-9]+)+)\b", text):
        r = clean_repo(cand)
        if r:
            return r
    return None


def resolve_repo(extracted: str | None, text: str) -> str | None:
    return clean_repo(extracted) or repo_from_text(text) or mag.last_repo()


def safe_json(prompt: str, schema: dict, max_tokens: int = 400) -> dict:
    """Parameter extraction that never crashes a task: on a bad answer, return {} and use fallbacks."""
    try:
        out = complete(prompt, schema=schema, max_tokens=max_tokens)
        return out if isinstance(out, dict) else {}
    except LLMError as e:
        if "JSON" in str(e):
            return {}
        raise


def obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props),
            "additionalProperties": False}


S = {"type": "string"}


def unified(a: str, b: str, name: str, limit: int = 40) -> str:
    diff = list(difflib.unified_diff(a.splitlines(), b.splitlines(), f"a/{name}", f"b/{name}", lineterm="", n=1))
    return "\n".join(diff[:limit]) + ("\n…" if len(diff) > limit else "")


# ---- question / chat ----------------------------------------------------------

def answer(st: dict) -> dict:
    text = complete(
        f"{ctx_block(st)}\n\nMessage from <@{st['user']}>: {st['text']}\n\n"
        "Reply helpfully. When you use a knowledge or memory item, cite its tag like [K1] or [E3].",
        system=SYSTEM, max_tokens=700)
    if not text.strip():
        text = "Sorry, I couldn't put together an answer to that. Could you rephrase it?"
    sources = sorted(set(re.findall(r"\[(K\d+|E\d+|F\d+|R\d+)\]", text)))
    srcs = []
    for tag in sources:
        if tag.startswith("K"):
            i = int(tag[1:]) - 1
            if i < len(st.get("knowledge_sources", [])):
                srcs.append(f"{tag} {st['knowledge_sources'][i]}")
        else:
            srcs.append(f"{tag} memory")
    if srcs:
        text += "\n_Sources: " + ", ".join(srcs) + "_"
    return {"reply": text}


# ---- create repo + README -------------------------------------------------------

def write_readme(st: dict, repo: str, description: str, focus: str, current: str = "") -> str:
    prompt = (f"{ctx_block(st)}\n\nRequest: {st['text']}\nRepository: {repo}\nDescription: {description}\n"
              f"Focus: {focus}\n")
    if current:
        prompt += f"\nCurrent README:\n{current[:6000]}\n\nRewrite the README applying the request. Keep useful content."
    else:
        prompt += ("\nWrite a professional README.md for this new repository: title, one-line summary, "
                   "problem it solves, features, tech stack, getting started, team (only if known), license note. "
                   "Use facts from KNOWLEDGE where relevant. Do not invent people, dates, links, or files and "
                   "scripts the repository does not contain yet.")
    out = complete(prompt + "\nReturn only the Markdown.", system=SYSTEM, max_tokens=1800)
    out = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", out.strip())
    if not out.lstrip().startswith("#"):
        out = f"# {repo}\n\n{out}"
    return out.strip() + "\n"


def prep_create_repo(st: dict) -> dict:
    p = safe_json(f"{ctx_block(st)}\n\nExtract the repository request from this message: {st['text']}\n"
                 "repo_name: short kebab-case name. description: one sentence. readme_focus: what the README "
                 "should cover.", schema=obj({"repo_name": S, "description": S, "readme_focus": S}), max_tokens=300)
    repo = clean_repo(p.get("repo_name")) or repo_from_text(st["text"]) or "new-project"
    desc = p.get("description") or f"{repo} project"
    progress = live(st, f":hammer_and_wrench: Working on `{repo}`…")
    existed = github.repo_exists(repo)
    if not existed:
        progress(f":hammer_and_wrench: Creating {'private' if settings()['github']['private_repos'] else 'public'} "
                 f"repo `{github.owner()}/{repo}`…")
        info = github.create_repo(repo, desc)
    else:
        info = github.get_repo(repo)
    progress(f":memo: Writing the README with {brain()}…")
    current = github.get_file(repo, "README.md") or ""
    readme = write_readme(st, repo, desc, p.get("readme_focus", ""), current if existed else "")
    branch = f"toolsbot/readme-{st['task_id'].lower()}"
    sha = github.commit_files(repo, {"README.md": readme}, "Add project README", branch)
    pr = github.open_pr(repo, branch, "Add project README",
                        f"README drafted by ToolsBot for task {st['task_id']}.\n\nRequested in Slack: {st['text'][:300]}")
    mag.add_episode(st["task_id"], "commit", f"Committed README draft {sha[:7]} to {repo} on {branch}",
                    {"repo": repo, "sha": sha, "branch": branch, "pr": pr["number"]}, 4)
    progress(f":white_check_mark: {'Created' if not existed else 'Found'} <{info['html_url']}|{info['full_name']}> "
             f"and opened <{pr['html_url']}|PR #{pr['number']}> with the README.")
    return {"proposal": {
        "step": "merge_pr", "risk": 1, "approve_label": "Approve & merge",
        "title": f"Merge README into {repo}",
        "summary": (f"Repo <{info['html_url']}|{info['full_name']}> is {'ready' if not existed else 'there'}. "
                    f"The README is waiting in <{pr['html_url']}|PR #{pr['number']}> "
                    f"({len(readme.splitlines())} lines). Tap *Approve* to merge it into `main`."),
        "preview": "\n".join(readme.splitlines()[:22]),
        "data": {"repo": repo, "pr": pr["number"], "branch": branch, "pr_url": pr["html_url"],
                 "repo_url": info["html_url"], "what": "README"},
    }}


def exec_merge_pr(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        github.close_pr(d["repo"], d["pr"], d["branch"])
        mag.add_episode(st["task_id"], "rejected", f"{d['what']} PR #{d['pr']} on {d['repo']} was rejected and closed",
                        {"repo": d["repo"]}, 4)
        return {"result": f"Closed PR #{d['pr']} without merging. Nothing changed on `main`."}
    res = github.merge_pr(d["repo"], d["pr"], f"{d['what']} (#{d['pr']})")
    github.delete_branch(d["repo"], d["branch"])
    sha = res.get("sha", "")
    mag.add_episode(st["task_id"], "merge", f"Merged {d['what']} PR #{d['pr']} into {d['repo']} main as {sha[:7]}",
                    {"repo": d["repo"], "sha": sha, "pr": d["pr"], "url": d.get("repo_url")}, 7)
    return {"result": f"Merged <{d['pr_url']}|PR #{d['pr']}> into `main` (commit `{sha[:7]}`). "
                      f"Repo: {d.get('repo_url', '')}"}


# ---- README edit -------------------------------------------------------------------

def prep_readme_edit(st: dict) -> dict:
    p = safe_json(f"Extract from this request the repository name (or empty) and the change wanted.\n"
                 f"Message: {st['text']}", schema=obj({"repo_name": S, "instruction": S}), max_tokens=200)
    repo = resolve_repo(p.get("repo_name"), st["text"])
    if not repo or not github.repo_exists(repo):
        return {"reply": f"I couldn't find the repo{f' `{repo}`' if repo else ''}. Which repository should I edit?"}
    progress = live(st, f":memo: Reading `README.md` in `{repo}`…")
    current = github.get_file(repo, "README.md") or f"# {repo}\n"
    new = write_readme(st, repo, "", p.get("instruction") or st["text"], current)
    if new.strip() == current.strip():
        return {"reply": "The README already says that, so there's nothing to change."}
    branch = f"toolsbot/readme-{st['task_id'].lower()}"
    sha = github.commit_files(repo, {"README.md": new}, f"Update README: {p.get('instruction', '')[:60]}", branch)
    pr = github.open_pr(repo, branch, "Update README", f"Requested in Slack: {st['text'][:300]}")
    mag.add_episode(st["task_id"], "commit", f"Committed README update {sha[:7]} to {repo}",
                    {"repo": repo, "sha": sha, "pr": pr["number"]}, 4)
    progress(f":white_check_mark: Opened <{pr['html_url']}|PR #{pr['number']}> on `{repo}`.")
    return {"proposal": {
        "step": "merge_pr", "risk": 1, "approve_label": "Approve & merge",
        "title": f"Update README in {repo}", "summary": f"Change: _{p.get('instruction') or st['text']}_\n"
                                                      f"Review <{pr['html_url']}|PR #{pr['number']}> or tap Approve.",
        "preview": unified(current, new, "README.md"),
        "data": {"repo": repo, "pr": pr["number"], "branch": branch, "pr_url": pr["html_url"],
                 "repo_url": github.get_repo(repo)["html_url"], "what": "README update"},
    }}


# ---- small code change ----------------------------------------------------------------

def prep_code_change(st: dict) -> dict:
    p = safe_json(f"Extract from this request the repository name (or empty), the file path mentioned (or empty) "
                 f"and the change wanted.\nMessage: {st['text']}",
                 schema=obj({"repo_name": S, "file_path": S, "instruction": S}), max_tokens=200)
    repo = resolve_repo(p.get("repo_name"), st["text"])
    if not repo or not github.repo_exists(repo):
        return {"reply": "Which repository is this change for? I couldn't find it."}
    files = [f for f in github.list_files(repo) if re.search(r"\.(py|js|ts|html|css|md|toml|txt|yml|yaml|json)$", f)]
    if not files:
        return {"reply": f"`{repo}` has no source files yet."}
    path = p.get("file_path", "").strip().lstrip("./")
    if path not in files:
        match = [f for f in files if path and f.endswith(path)]
        if match:
            path = match[0]
        else:
            pick = safe_json(f"Which file should change for this request?\nRequest: {st['text']}\nFiles:\n"
                            + "\n".join(files[:200]),
                            schema=obj({"file_path": {"type": "string", "enum": files[:200]}}), max_tokens=100)
            path = pick.get("file_path", "")
            if path not in files:
                return {"reply": f"Which file in `{repo}` should I change?"}
    progress = live(st, f":mag: Editing `{path}` in `{repo}`…")
    current = github.get_file(repo, path) or ""
    out = safe_json(f"Apply this change to the file and return the complete new file.\nChange: "
                   f"{p.get('instruction') or st['text']}\nFile `{path}`:\n{current[:12000]}",
                   schema=obj({"new_content": S, "summary": S}), max_tokens=4000)
    new = out.get("new_content", "")
    if not new.strip() or new.strip() == current.strip():
        return {"reply": f"I couldn't produce a change for `{path}`. Could you describe it more precisely?"}
    if path.endswith(".py"):
        try:
            compile(new, path, "exec")
        except SyntaxError as e:
            return {"reply": f"My edit to `{path}` had a syntax error (line {e.lineno}), so I didn't push it. "
                             "Try the Claude brain for larger edits: `/toolsbot brain claude`."}
    branch = f"toolsbot/change-{st['task_id'].lower()}"
    sha = github.commit_files(repo, {path: new if new.endswith("\n") else new + "\n"}, out.get("summary", "Code change")[:70], branch)
    pr = github.open_pr(repo, branch, out.get("summary", "Code change")[:70], f"Requested in Slack: {st['text'][:300]}")
    mag.add_episode(st["task_id"], "commit", f"Committed code change {sha[:7]} to {path} in {repo}",
                    {"repo": repo, "sha": sha, "pr": pr["number"], "file": path}, 5)
    progress(f":white_check_mark: Opened <{pr['html_url']}|PR #{pr['number']}>: {out.get('summary', '')}")
    return {"proposal": {
        "step": "merge_pr", "risk": 2, "approve_label": "Approve & merge",
        "title": f"Merge code change in {repo}", "confirm": f"Merge the change to {path} into main?",
        "summary": f"*{out.get('summary', 'Code change')}*\nFile `{path}` · <{pr['html_url']}|PR #{pr['number']}>",
        "preview": unified(current, new, path),
        "data": {"repo": repo, "pr": pr["number"], "branch": branch, "pr_url": pr["html_url"],
                 "repo_url": github.get_repo(repo)["html_url"], "what": "Code change"},
    }}


# ---- collaborator --------------------------------------------------------------------

def prep_add_collaborator(st: dict) -> dict:
    p = safe_json(f"Extract the GitHub username to add, the repository name (or empty) and the permission "
                 f"(pull = read, push = write, maintain).\nMessage: {st['text']}",
                 schema=obj({"github_username": S, "repo_name": S,
                             "permission": {"type": "string", "enum": ["pull", "push", "maintain"]}}), max_tokens=150)
    login = (p.get("github_username") or "").strip().lstrip("@")
    repo = resolve_repo(p.get("repo_name"), st["text"])
    if not login:
        return {"reply": "Which GitHub username should I add?"}
    user = github.user_exists(login)
    if not user:
        return {"reply": f"GitHub user `{login}` doesn't exist. Can you check the spelling?"}
    if not repo or not github.repo_exists(repo):
        return {"reply": f"Which repo should `{login}` get access to?"}
    perm = p.get("permission") or "push"
    return {"proposal": {
        "step": "invite", "risk": 2, "approve_label": "Approve & invite",
        "title": f"Add {login} to {repo}", "confirm": f"Give {login} {perm} access to {repo}?",
        "summary": (f"Invite <{user['html_url']}|{login}>"
                    + (f" ({user['name']})" if user.get("name") else "")
                    + f" to `{github.full(repo)}` with *{perm}* access."),
        "data": {"repo": repo, "login": login, "permission": perm},
    }}


def exec_invite(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        return {"result": f"OK, I didn't invite `{d['login']}`."}
    github.add_collaborator(d["repo"], d["login"], d["permission"])
    mag.add_episode(st["task_id"], "access", f"Invited {d['login']} to {d['repo']} with {d['permission']} access",
                    {"repo": d["repo"], "login": d["login"]}, 6)
    return {"result": f"Invited `{d['login']}` to `{github.full(d['repo'])}` ({d['permission']}). "
                      "They'll get an email and a GitHub notification to accept."}


# ---- project setup: Docker + base prototype ----------------------------------------------

SPEC_SCHEMA = obj({
    "project_name": S, "repo_name": S, "title": S, "description": S, "entity": S, "entity_plural": S,
    "fields": {"type": "array", "items": obj({"name": S, "type": {"type": "string",
                                                                  "enum": ["str", "int", "float", "bool", "date"]}})},
    "sample_rows": {"type": "array", "items": {"type": "string"}},
}, ["project_name", "repo_name", "title", "description", "entity", "entity_plural", "fields", "sample_rows"])


def prep_project_setup(st: dict) -> dict:
    ok, info = docker.available()
    if not ok:
        return {"reply": f":warning: I can't set up the environment yet: {info} Start Docker Desktop and ask again."}
    last = mag.last_repo()
    spec_raw = safe_json(
        f"{ctx_block(st)}\n\nMost recent repo: {last or 'none'}\nRequest: {st['text']}\n\n"
        "Design the base prototype as a small CRUD web app.\n"
        "- title: the app's product name, e.g. CampusEvents\n"
        "- description: one sentence on what the app does for its users\n"
        "- entity: the main thing it stores (singular, snake_case); entity_plural: its plural\n"
        "- fields: 3-6 fields with types str, int, float, bool or date; the first field must be a str title or name\n"
        "- sample_rows: 3 realistic rows, each ONE string with the values in field order separated by ' | '\n"
        "- project_name and repo_name: kebab-case; reuse the most recent repo when the request refers to the "
        "existing project.",
        SPEC_SCHEMA, max_tokens=900)
    spec = project.normalize_spec(spec_raw, fallback_name=last or "project")
    repo = clean_repo(spec_raw.get("repo_name")) or last or spec["project_name"]
    if last and repo != last and last.replace("-", "") in st["text"].lower().replace("-", "").replace(" ", ""):
        repo = last
    spec["project_name"] = project.slugify(repo)
    folder = Path(settings()["project_mode"]["projects_dir"]) / spec["project_name"]
    deps = "\n".join(f"• `{p}{v.split(';')[0].strip()}`  {why}" for p, v, why in project.REQUIREMENTS)
    fields = ", ".join(f"`{f['name']}` ({f['type']})" for f in spec["fields"])
    return {"proposal": {
        "step": "build_env", "risk": 2, "approve_label": "Approve & build",
        "title": f"Set up Docker environment for {spec['title']}",
        "confirm": "This writes files to your laptop, builds a Docker image and installs dependencies.",
        "summary": (f"*Plan*\n1. Create the project in `{folder}`\n2. Build a Docker image (Python 3.12) and install "
                    f"dependencies\n3. Run the tests and a lint check inside the container\n4. Start it on your "
                    f"laptop and open it in VS Code\n\n*Stack:* FastAPI · SQLite · HTML/JS · pytest · Docker · Dev Container\n"
                    f"*Data model:* `{spec['entity']}` with {fields}\n*Dependencies:*\n{deps}"),
        "data": {"spec": spec, "repo": repo},
    }}


def exec_build_env(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        return {"result": "OK, I didn't touch your laptop."}
    spec, repo = d["spec"], d["repo"]
    repo_url = f"https://github.com/{github.full(repo)}" if github.repo_exists(repo) else ""
    root, files = project.write(spec, repo_url)
    say(st, f":file_folder: Created *{len(files)} files* in `{root}`\n```{project.tree(files, spec['project_name'])}```")
    image = f"toolsbot/{spec['project_name']}:dev"
    progress = live(st, ":package: Checking the dependency wheels on the laptop…")
    wh = docker.prefetch(root / "requirements.txt", root / "wheels", lambda msg: progress(f":package: {msg}"))
    progress(f":package: {wh['wheels']} dependency wheels ready "
             f"({'offline build' if wh['offline'] else 'some will come from PyPI'}). Building the Docker image…")

    def on_progress(head: str, tail: list[str]) -> None:
        progress(f":whale: *{head}*\n```" + "\n".join(tail[-10:]) + "```")

    built = docker.build(root, image, on_progress)
    pkgs = [p for p in built["installed"]] or built["collected"]
    progress(f":package: Installed *{len(pkgs)} packages* in the image: "
             + ", ".join(f"`{p}`" for p in pkgs[:24]) + (" …" if len(pkgs) > 24 else ""))
    passed, test_line = docker.test(image)
    issues, lint_out = docker.lint(image)
    say(st, f"{':white_check_mark:' if passed else ':x:'} *Tests:* {test_line}\n"
            f"{':white_check_mark:' if issues == 0 else ':warning:'} *Lint (ruff):* "
            f"{lint_out if issues == 0 else f'{issues} issue(s)'}" + (f"\n```{lint_out}```" if issues else ""))
    port = docker.free_port(settings()["project_mode"]["base_port"])
    name = f"toolsbot-{spec['project_name']}"
    cid = docker.start(image, name, port, root / "data")
    healthy = docker.wait_healthy(port)
    if settings()["project_mode"]["open_in_vscode"] and shutil.which("code"):
        subprocess.Popen([shutil.which("code"), str(root)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lan = docker.lan_ip()
    sample = docker.sample(port, f"/api/{spec['entity_plural']}")
    mag.add_episode(st["task_id"], "environment",
                    f"Built Docker environment {image} for {spec['title']} at {root}, running on port {port}. "
                    f"Tests: {test_line}. Installed {len(pkgs)} packages.",
                    {"repo": repo, "path": str(root), "port": port, "image": image, "container": name}, 7)
    result = (f"{':rocket:' if healthy else ':warning:'} *{spec['title']}* is "
              f"{'running' if healthy else 'started but not answering yet'} in container `{name}` (`{cid}`)\n"
              f"• Web page: http://localhost:{port}  ·  API docs: http://localhost:{port}/docs\n"
              f"• From your phone on the same Wi-Fi: http://{lan}:{port}\n"
              f"• Files: `{root}` (opened in VS Code)\n"
              f"• Sample from `/api/{spec['entity_plural']}`:\n```{sample[:500]}```")
    say(st, result)
    return {"result": f"Environment ready on port {port}.", "proposal": {
        "step": "push_proto", "risk": 1, "approve_label": "Approve & push",
        "title": f"Push the prototype to {repo}",
        "summary": (f"Commit all {len(files)} files to "
                    f"{'`' + github.full(repo) + '`' if repo_url else 'a new repo `' + repo + '`'} through a pull "
                    f"request and merge it, so Vijay and the mentor can see the code."),
        "data": {"repo": repo, "path": str(root), "spec": spec},
    }}


def exec_push_proto(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        return {"result": "OK, the prototype stays only on your laptop."}
    repo, spec = d["repo"], d["spec"]
    if not github.repo_exists(repo):
        github.create_repo(repo, spec["description"])
    root = Path(d["path"])
    files = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if (p.is_file() and not rel.startswith(("data/", ".pytest_cache", ".ruff_cache"))
                and "__pycache__" not in rel and not rel.endswith(".whl")):
            if rel == "README.md" and github.get_file(repo, "README.md"):
                rel = "docs/PROTOTYPE.md"
            files[rel] = p.read_text(encoding="utf-8", errors="replace")
    branch = f"toolsbot/prototype-{st['task_id'].lower()}"
    sha = github.commit_files(repo, files, f"Add {spec['title']} base prototype", branch)
    pr = github.open_pr(repo, branch, f"Add {spec['title']} base prototype",
                        "FastAPI + SQLite prototype with Docker, tests and a Dev Container. Built by ToolsBot.")
    res = github.merge_pr(repo, pr["number"], f"Add {spec['title']} base prototype (#{pr['number']})")
    github.delete_branch(repo, branch)
    url = github.get_repo(repo)["html_url"]
    mag.add_episode(st["task_id"], "merge", f"Pushed and merged the {spec['title']} prototype into {repo} "
                    f"({len(files)} files, commit {res.get('sha', sha)[:7]})",
                    {"repo": repo, "sha": res.get("sha", sha), "pr": pr["number"], "url": url}, 8)
    return {"result": f"Merged <{pr['html_url']}|PR #{pr['number']}> with {len(files)} files into <{url}|{repo}>.",
            "proposal": {
                "step": "remember", "risk": 0, "approve_label": "Remember",
                "title": "Remember this project?",
                "summary": f"_{spec['title']} (repo {repo}) is a FastAPI + SQLite app about {spec['entity_plural']}; "
                           f"the code is in {root} and the Docker image is toolsbot/{spec['project_name']}:dev._",
                "data": {"fact": f"{spec['title']} (repo {repo}) is a FastAPI + SQLite app about "
                                 f"{spec['entity_plural']}; code at {root}; image toolsbot/{spec['project_name']}:dev."},
            }}


# ---- memory --------------------------------------------------------------------------------

def prep_remember(st: dict) -> dict:
    fact = re.sub(r"^\W*(@?\w+[,:]?\s+)?(please\s+)?(remember|note|keep in mind|don't forget|save this)"
                  r"(\s+that)?[:\s-]*", "", st["text"], flags=re.I).strip() or st["text"]
    fact = fact[0].upper() + fact[1:]
    if not settings()["memory"]["facts_need_approval"]:
        fid = mag.add_fact(fact, f"slack:{st['user']}")
        return {"reply": f":brain: Saved to memory as `F{fid}`."}
    return {"proposal": {"step": "remember", "risk": 0, "approve_label": "Remember",
                         "title": "Remember this?", "summary": f"_{fact}_", "data": {"fact": fact}}}


def exec_remember(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        return {"result": "OK, I won't remember that."}
    fid = mag.add_fact(d["fact"], f"slack:{st['user']}")
    return {"result": f":brain: Saved to long-term memory as `F{fid}`. Use `/toolsbot forget F{fid}` to remove it."}


# ---- email ---------------------------------------------------------------------------------

def prep_send_email(st: dict) -> dict:
    if not gmail.configured():
        return {"reply": "Gmail isn't connected yet. Add `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` to `.env`."}
    contacts = settings()["email"]["contacts"]
    p = safe_json(
        f"{ctx_block(st)}\n\nKnown contacts: {json.dumps(contacts)}\nRequest: {st['text']}\n\n"
        "Write the email. 'to' must be an email address from the contacts, knowledge or the request; empty if "
        "unknown. Use real repo links and facts from MEMORY. Sign off as the team.",
        schema=obj({"to": S, "subject": S, "body": S}), max_tokens=700)
    to = (p.get("to") or "").strip()
    if to.lower() in {k.lower() for k in contacts}:
        to = {k.lower(): v for k, v in contacts.items()}[to.lower()]
    if not p.get("body") or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to):
        return {"reply": "Who should I send it to? I need an email address (or add a contact in `toolsbot.yaml`)."}
    return {"proposal": {"step": "send_email", "risk": 2, "approve_label": "Approve & send",
                         "title": f"Send email to {to}", "confirm": f"Send this email to {to}?",
                         "summary": f"*To:* {to}\n*Subject:* {p['subject']}", "preview": p["body"],
                         "data": {"to": to, "subject": p["subject"], "body": p["body"]}}}


def exec_send_email(st: dict, d: dict, approved: bool) -> dict:
    if not approved:
        return {"result": "OK, the email was not sent."}
    gmail.send(d["to"], d["subject"], d["body"])
    mag.add_episode(st["task_id"], "email", f"Emailed {d['to']}: {d['subject']}", {"to": d["to"]}, 5)
    return {"result": f":email: Sent to {d['to']}."}


ACTION_NOTICE = {
    "create_repo": ":eyes: That sounds like a task for me: a new repo with a README. On it.",
    "readme_edit": ":eyes: I can make that README change. Preparing a pull request.",
    "code_change": ":eyes: I can make that code change. Preparing a pull request.",
    "add_collaborator": ":eyes: I can handle that access request.",
    "project_setup": ":eyes: I can set up that environment. Here's my plan.",
    "remember": ":eyes: Want me to remember that?",
    "send_email": ":eyes: I can draft that email.",
}

PREPARE = {
    "create_repo": prep_create_repo, "readme_edit": prep_readme_edit, "code_change": prep_code_change,
    "add_collaborator": prep_add_collaborator, "project_setup": prep_project_setup,
    "remember": prep_remember, "send_email": prep_send_email,
    "question": answer, "chat": answer,
}
EXECUTE = {
    "merge_pr": exec_merge_pr, "invite": exec_invite, "build_env": exec_build_env, "push_proto": exec_push_proto,
    "remember": exec_remember, "send_email": exec_send_email,
}
