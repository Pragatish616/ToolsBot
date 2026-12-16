"""Offline tests: no Slack, GitHub, Docker or model needed."""
import ast
import json

import pytest

from toolsbot import db
from toolsbot.thermal.guard import COOLDOWN, NORMAL, PAUSED, ThermalGuard


@pytest.fixture(autouse=True)
def no_embeddings(monkeypatch):
    from toolsbot.knowledge import rag
    from toolsbot.memory import mag
    monkeypatch.setattr(mag, "embed", lambda texts: None)
    monkeypatch.setattr(rag, "embed", lambda texts: None)


# ---- thermal guard ------------------------------------------------------------

def test_thermal_modes_and_hysteresis():
    g = ThermalGuard()
    assert g.classify(60, NORMAL) == NORMAL
    assert g.classify(80, NORMAL) == COOLDOWN
    assert g.classify(82.9, COOLDOWN) == COOLDOWN
    assert g.classify(83, COOLDOWN) == PAUSED
    assert g.classify(78, PAUSED) == PAUSED          # still above resume_below_c
    assert g.classify(74, PAUSED) == NORMAL
    assert g.classify(None, NORMAL) == COOLDOWN       # unreadable = assume warm


# ---- detector ----------------------------------------------------------------------

def test_detector_beats_threshold_on_handwritten_messages():
    from toolsbot.detector.model import predict, train
    report = train(verbose=False)
    best = report["models"][report["selected"]]["heldout"]
    assert best["macro_f1"] >= 0.8, report
    assert predict("hey can you make a repo called campus-events with a readme")[0] == "create_repo"
    assert predict("lol ok")[0] == "chat"


# ---- project generator -------------------------------------------------------------

def test_prototype_renders_valid_python():
    from toolsbot.tools import project
    spec = project.normalize_spec({
        "project_name": "Campus Events", "title": "CampusEvents", "description": "Campus events for clubs",
        "entity": "events", "entity_plural": "events",
        "fields": [{"name": "title", "type": "str"}, {"name": "date", "type": "date"},
                   {"name": "seats", "type": "int"}, {"name": "class", "type": "str"}, {"name": "free", "type": "bool"}],
        "sample_rows": [["Hackathon", "2026-12-20", "120", "Room 1", "true"]],
    })
    assert spec["project_name"] == "campus-events"
    assert spec["entity"] == "event" and spec["entity_plural"] == "events"
    assert "class_" in [f["name"] for f in spec["fields"]]        # keyword made safe
    files = project.render(spec)
    for path, src in files.items():
        if path.endswith(".py"):
            ast.parse(src, filename=path)
    assert json.loads(files[".devcontainer/devcontainer.json"])["service"] == "app"
    assert "Hackathon" in files["app/db.py"]
    assert "FROM python:3.12-slim" in files["Dockerfile"]


def test_generated_prototype_passes_its_own_tests(tmp_path):
    pytest.importorskip("fastapi")
    import subprocess
    import sys

    from toolsbot.tools import project
    spec = project.normalize_spec({
        "project_name": "gen-check", "title": "GenCheck", "description": "check",
        "entity": "event", "entity_plural": "events",
        "fields": [{"name": "title", "type": "str"}, {"name": "date", "type": "date"},
                   {"name": "seats", "type": "int"}, {"name": "price", "type": "float"}, {"name": "free", "type": "bool"}],
        "sample_rows": ["Hackathon | 2026-12-20 | 200 | 0 | true", "Workshop | 2026-12-21 | 60 | 49.5 | false"],
    })
    files = project.render(spec)
    assert "'free': True" in files["app/db.py"] and "'free': False" in files["app/db.py"]
    assert "'price': 49.5" in files["app/db.py"]
    for rel, content in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content, encoding="utf-8")
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=tmp_path,
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    assert "6 passed" in out.stdout


# ---- memory --------------------------------------------------------------------------

def test_memory_recall_ranks_relevant_and_forget():
    from toolsbot.memory import mag
    mag.add_episode("T1", "merge", "Merged README PR #1 into campus-events", {"repo": "campus-events", "sha": "abc1234"}, 7)
    mag.add_episode("T2", "conversation", "Talked about lunch plans", {}, 2)
    fid = mag.add_fact("The final review is on 22 December", "test")
    top = mag.recall("when is the final review", k=1)
    assert top[0].kind == "fact" and "22 December" in top[0].text
    assert mag.last_repo() == "campus-events"
    assert mag.commits()[0]["sha"] == "abc1234"
    assert mag.forget(f"F{fid}")
    assert all(m.kind != "fact" for m in mag.recall("final review"))


# ---- full agent loop with approval ---------------------------------------------------

def test_agent_waits_for_approval_then_executes(monkeypatch):
    from toolsbot.agent import graph, runner, skills

    calls = []
    monkeypatch.setitem(skills.PREPARE, "create_repo", lambda st: {"proposal": {
        "step": "merge_pr", "risk": 1, "title": "Merge README into demo-app", "summary": "PR #1",
        "data": {"repo": "demo-app"}}})
    monkeypatch.setitem(skills.EXECUTE, "merge_pr",
                        lambda st, d, ok: calls.append(ok) or {"result": "merged" if ok else "closed"})
    monkeypatch.setattr(graph.rag, "search", lambda q: [])

    tid = runner.start("can you create a repo called demo-app with a readme", "UVIJAY", "C1", None, True)
    assert db.get_task(tid)["status"] == "waiting_approval"
    assert calls == []                                            # nothing ran before the tap

    assert "Only" in runner.resume(tid, "approve", "UVIJAY")      # requester can't approve
    assert calls == []

    assert runner.resume(tid, "approve", "UAPPROVER") is None
    assert calls == [True]
    assert db.get_task(tid)["status"] == "done"
    assert "already handled" in runner.resume(tid, "approve", "UAPPROVER")


def test_reject_and_untagged_chatter_is_ignored(monkeypatch):
    from toolsbot.agent import graph, runner, skills
    monkeypatch.setitem(skills.PREPARE, "add_collaborator", lambda st: {"proposal": {
        "step": "invite", "risk": 2, "title": "Add x", "summary": "", "data": {}}})
    monkeypatch.setitem(skills.EXECUTE, "invite", lambda st, d, ok: {"result": "invited" if ok else "skipped"})
    monkeypatch.setattr(graph.rag, "search", lambda q: [])

    assert runner.start("haha see you tomorrow", "UVIJAY", "C1", "1.0", False) is None
    tid = runner.start("please add vijay-k as a collaborator on campus-events", "UVIJAY", "C1", "2.0", False)
    assert tid and db.get_task(tid)["status"] == "waiting_approval"
    runner.resume(tid, "reject", "UAPPROVER")
    assert db.get_task(tid)["status"] == "rejected"


def test_repo_name_helpers():
    from toolsbot.agent import skills
    assert skills.repo_from_text("create a repo called fest-tickets please") == "fest-tickets"
    assert skills.repo_from_text("make the campus-events repo") == "campus-events"
    assert skills.clean_repo("the") is None
