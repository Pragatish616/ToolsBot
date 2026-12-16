"""Docker tool: build images, run tests inside containers, start environments."""
from __future__ import annotations

import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

import httpx

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DockerError(RuntimeError):
    pass


def _docker() -> str:
    exe = shutil.which("docker")
    if not exe:
        raise DockerError("Docker is not installed.")
    return exe


def available() -> tuple[bool, str]:
    try:
        out = subprocess.run([_docker(), "info", "--format", "{{.ServerVersion}}"], capture_output=True,
                             text=True, timeout=20, creationflags=NO_WINDOW)
        if out.returncode == 0 and out.stdout.strip():
            return True, out.stdout.strip()
        return False, "Docker Desktop is not running."
    except (DockerError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def stream(args: list[str], cwd: Path | None, on_line: Callable[[str], None], timeout: int = 1200) -> int:
    proc = subprocess.Popen([_docker(), *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    start = time.time()
    assert proc.stdout
    for line in proc.stdout:
        on_line(line.rstrip())
        if time.time() - start > timeout:
            proc.kill()
            raise DockerError("timed out")
    return proc.wait()


def run(args: list[str], cwd: Path | None = None, timeout: int = 600) -> tuple[int, str]:
    out = subprocess.run([_docker(), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=timeout, creationflags=NO_WINDOW)
    return out.returncode, (out.stdout + out.stderr).strip()


# Linux wheels for the python:3.12-slim image, downloaded on the host.
WHEEL_TARGET = ["--only-binary=:all:", "--python-version", "3.12", "--implementation", "cp",
                "--platform", "manylinux_2_28_x86_64", "--platform", "manylinux_2_17_x86_64",
                "--platform", "manylinux2014_x86_64", "--platform", "linux_x86_64"]


def prefetch(requirements: Path, dest: Path, on_progress: Callable[[str], None], timeout: int = 1800) -> dict:
    """Keep a wheelhouse on the laptop and copy it into the project, so `docker build` installs offline.

    The first project downloads the wheels once (slow networks are fine, progress is kept between tries).
    Later builds check the wheelhouse offline in about a second and never touch PyPI.
    """
    from ..config import DATA_DIR
    house = DATA_DIR / "wheelhouse"
    house.mkdir(parents=True, exist_ok=True)
    # Markers like `; sys_platform != "win32"` would be judged against this Windows laptop, not the
    # Linux image, so the downloaded list drops them and keeps every pinned package.
    linux_reqs = house / "requirements.linux.txt"
    linux_reqs.write_text("\n".join(line.split("#")[0].split(";")[0].strip()
                                    for line in requirements.read_text(encoding="utf-8").splitlines()
                                    if line.split("#")[0].strip()) + "\n", encoding="utf-8")
    pip = [sys.executable, "-m", "pip", "download", "--disable-pip-version-check", *WHEEL_TARGET,
           "-r", str(linux_reqs)]
    with tempfile.TemporaryDirectory() as tmp:
        check = subprocess.run(pip + ["--no-index", "--find-links", str(house), "-d", tmp], capture_output=True,
                               text=True, timeout=300, creationflags=NO_WINDOW)
    cached = check.returncode == 0
    if not cached:
        saved = 0
        on_progress("Downloading dependency wheels to the laptop (first build only)…")
        proc = subprocess.Popen(pip + ["--retries", "10", "--timeout", "60", "--find-links", str(house),
                                       "-d", str(house)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        start = time.time()
        assert proc.stdout
        for line in proc.stdout:
            if line.lstrip().startswith(("Saved", "File was already downloaded")):
                saved += 1
                on_progress(f"Downloading dependency wheels: {saved} saved")
            if time.time() - start > timeout:
                proc.kill()
                break
        cached = proc.wait() == 0
    dest.mkdir(parents=True, exist_ok=True)
    wheels = list(house.glob("*.whl"))
    for w in wheels:
        shutil.copy2(w, dest / w.name)
    return {"offline": cached, "wheels": len(wheels)}


PKG_RE = re.compile(r"(Collecting|Processing|Saved|Installing collected packages:|Successfully installed)\s*(.*)")


def build(path: Path, image: str, on_progress: Callable[[str, list[str]], None]) -> dict:
    """Build with plain progress, reporting dependency installs as they happen."""
    collected: list[str] = []
    installed: list[str] = []
    tail: list[str] = []
    last_push = 0.0

    def on_line(line: str) -> None:
        nonlocal last_push
        clean = re.sub(r"^#\d+\s+[\d.]+\s*", "", line).strip()
        if not clean:
            return
        m = PKG_RE.search(clean)
        if m:
            if m.group(1) in ("Collecting", "Processing", "Saved"):
                pkg = m.group(2).split()[0].rsplit("/", 1)[-1].split("-")[0] if m.group(2) else ""
                if pkg and pkg not in collected:
                    collected.append(pkg)
            elif m.group(1) == "Successfully installed":
                installed.extend(m.group(2).split())
        tail.append(clean[:160])
        del tail[:-12]
        if time.time() - last_push > 1.5:
            last_push = time.time()
            on_progress(f"Installing dependencies: {len(collected)} packages collected", list(tail))

    # --no-cache so every build really installs (and shows) its dependencies; the wheels
    # copied in by prefetch() keep that offline and fast.
    code = stream(["build", "--no-cache", "--progress=plain", "-t", image, "."], path, on_line)
    on_progress(f"Build finished with exit code {code}", list(tail))
    if code != 0:
        raise DockerError("docker build failed:\n" + "\n".join(tail[-8:]))
    return {"collected": collected, "installed": installed}


def test(image: str) -> tuple[bool, str]:
    code, out = run(["run", "--rm", image, "python", "-m", "pytest", "-q", "--no-header"], timeout=300)
    summary = [ln for ln in out.splitlines() if re.search(r"passed|failed|error", ln)]
    return code == 0, (summary[-1] if summary else out[-300:])


def lint(image: str) -> tuple[int, str]:
    code, out = run(["run", "--rm", image, "ruff", "check", ".", "--output-format", "concise"], timeout=120)
    if code == 0:
        return 0, "No issues found."
    issues = [ln for ln in out.splitlines() if re.match(r"^\S+:\d+:\d+:", ln)]
    return len(issues), "\n".join(issues[:10])


def free_port(start: int) -> int:
    for port in range(start, start + 200):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise DockerError("no free port")


def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def start(image: str, name: str, port: int, data_dir: Path) -> str:
    run(["rm", "-f", name], timeout=60)
    data_dir.mkdir(parents=True, exist_ok=True)
    code, out = run(["run", "-d", "--name", name, "-p", f"{port}:8000", "-v", f"{data_dir.resolve()}:/app/data",
                     "--restart", "unless-stopped", image], timeout=120)
    if code != 0:
        raise DockerError("docker run failed: " + out[-400:])
    return out.strip()[:12]


def wait_healthy(port: int, seconds: int = 45) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def sample(port: int, path: str) -> str:
    try:
        return httpx.get(f"http://127.0.0.1:{port}{path}", timeout=5).text[:600]
    except httpx.HTTPError as e:
        return str(e)
