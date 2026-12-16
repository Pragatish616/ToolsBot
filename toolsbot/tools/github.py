"""GitHub REST tool. Uses GITHUB_TOKEN from .env, or the GitHub CLI's login."""
from __future__ import annotations

import base64
import shutil
import subprocess
import time
from functools import lru_cache

import httpx

from ..config import env, settings

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _token() -> str:
    tok = env("GITHUB_TOKEN")
    if tok:
        return tok
    gh = shutil.which("gh")
    if gh:
        out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    raise GitHubError("No GitHub access: set GITHUB_TOKEN in .env or run `gh auth login`.")


def _req(method: str, path: str, **kw) -> dict | list | None:
    headers = {"Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ToolsBot"}
    for attempt in range(3):
        try:
            r = httpx.request(method, API + path, headers=headers, timeout=30, **kw)
        except httpx.HTTPError as e:
            if attempt == 2:
                raise GitHubError(f"GitHub unreachable: {e}") from e
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code in (502, 503, 504) and attempt < 2:
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 204 or not r.content:
            if r.status_code >= 400:
                raise GitHubError(f"GitHub {method} {path} -> {r.status_code}")
            return None
        data = r.json()
        if r.status_code >= 400:
            msg = data.get("message", "") if isinstance(data, dict) else ""
            errs = data.get("errors") if isinstance(data, dict) else None
            raise GitHubError(f"GitHub {method} {path} -> {r.status_code}: {msg} {errs or ''}".strip())
        return data
    return None


@lru_cache(maxsize=1)
def me() -> str:
    return _req("GET", "/user")["login"]


def owner() -> str:
    return settings()["github"]["owner"] or me()


def full(repo: str) -> str:
    return repo if "/" in repo else f"{owner()}/{repo}"


def repo_exists(repo: str) -> bool:
    try:
        _req("GET", f"/repos/{full(repo)}")
        return True
    except GitHubError:
        return False


def get_repo(repo: str) -> dict:
    return _req("GET", f"/repos/{full(repo)}")


def user_exists(login: str) -> dict | None:
    try:
        return _req("GET", f"/users/{login}")
    except GitHubError:
        return None


def create_repo(name: str, description: str, private: bool | None = None) -> dict:
    private = settings()["github"]["private_repos"] if private is None else private
    body = {"name": name, "description": description[:350], "private": private, "auto_init": True}
    org = settings()["github"]["owner"]
    path = f"/orgs/{org}/repos" if org and org != me() else "/user/repos"
    data = _req("POST", path, json=body)
    # GitHub creates the first commit asynchronously; wait until main exists.
    for _ in range(10):
        try:
            _req("GET", f"/repos/{data['full_name']}/git/ref/heads/{data['default_branch']}")
            break
        except GitHubError:
            time.sleep(1)
    return data


def default_branch(repo: str) -> str:
    return get_repo(repo)["default_branch"]


def get_file(repo: str, path: str, ref: str | None = None) -> str | None:
    try:
        params = {"ref": ref} if ref else None
        data = _req("GET", f"/repos/{full(repo)}/contents/{path}", params=params)
    except GitHubError:
        return None
    if isinstance(data, dict) and data.get("encoding") == "base64":
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    return None


def list_files(repo: str, ref: str | None = None) -> list[str]:
    ref = ref or default_branch(repo)
    data = _req("GET", f"/repos/{full(repo)}/git/trees/{ref}", params={"recursive": "1"})
    return [t["path"] for t in data.get("tree", []) if t["type"] == "blob"]


def commit_files(repo: str, files: dict[str, str], message: str, branch: str, base: str | None = None) -> str:
    """Commit several text files at once on `branch` (created from `base` if needed). Returns the sha."""
    r = full(repo)
    base = base or default_branch(repo)
    try:
        head = _req("GET", f"/repos/{r}/git/ref/heads/{branch}")["object"]["sha"]
    except GitHubError:
        head = _req("GET", f"/repos/{r}/git/ref/heads/{base}")["object"]["sha"]
        _req("POST", f"/repos/{r}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": head})
    base_tree = _req("GET", f"/repos/{r}/git/commits/{head}")["tree"]["sha"]
    tree = []
    for path, content in files.items():
        blob = _req("POST", f"/repos/{r}/git/blobs", json={"content": content, "encoding": "utf-8"})
        tree.append({"path": path.replace("\\", "/"), "mode": "100644", "type": "blob", "sha": blob["sha"]})
    new_tree = _req("POST", f"/repos/{r}/git/trees", json={"base_tree": base_tree, "tree": tree})
    commit = _req("POST", f"/repos/{r}/git/commits",
                  json={"message": message, "tree": new_tree["sha"], "parents": [head]})
    _req("PATCH", f"/repos/{r}/git/refs/heads/{branch}", json={"sha": commit["sha"]})
    return commit["sha"]


def open_pr(repo: str, branch: str, title: str, body: str, base: str | None = None) -> dict:
    pr = _req("POST", f"/repos/{full(repo)}/pulls",
              json={"title": title, "head": branch, "base": base or default_branch(repo), "body": body})
    reviewers = [u for u in settings()["github"]["reviewers"] if u and u.lower() != me().lower()]
    if reviewers:
        try:
            _req("POST", f"/repos/{full(repo)}/pulls/{pr['number']}/requested_reviewers",
                 json={"reviewers": reviewers})
        except GitHubError:
            pass  # reviewer must be a collaborator; not fatal
    return pr


def merge_pr(repo: str, number: int, title: str) -> dict:
    return _req("PUT", f"/repos/{full(repo)}/pulls/{number}/merge",
                json={"merge_method": "squash", "commit_title": title})


def close_pr(repo: str, number: int, branch: str | None = None) -> None:
    _req("PATCH", f"/repos/{full(repo)}/pulls/{number}", json={"state": "closed"})
    if branch:
        try:
            _req("DELETE", f"/repos/{full(repo)}/git/refs/heads/{branch}")
        except GitHubError:
            pass


def delete_branch(repo: str, branch: str) -> None:
    try:
        _req("DELETE", f"/repos/{full(repo)}/git/refs/heads/{branch}")
    except GitHubError:
        pass


def add_collaborator(repo: str, login: str, permission: str = "push") -> dict | None:
    return _req("PUT", f"/repos/{full(repo)}/collaborators/{login}", json={"permission": permission})


def comment(repo: str, number: int, text: str) -> None:
    _req("POST", f"/repos/{full(repo)}/issues/{number}/comments", json={"body": text})
