import json
import os
import subprocess
from pathlib import Path

import pytest

from server import projects


@pytest.fixture
def space(tmp_path):
    n = f"Limits {tmp_path.name}"
    p = projects.create(n)["path"]
    for d in ("code", "code/inner", "docs", "docs-private", "other"):
        (tmp_path / d).mkdir()
    projects.update(p, {"only": True, "folders": [{"path": str(tmp_path / "code"), "access": "edit"}, {"path": str(tmp_path / "docs"), "access": "read"}]})
    return p, tmp_path


def ask(p, tool, **i):
    r = projects.limit(p, {"tool_name": tool, "tool_input": i, "cwd": p, "session_id": "s1"})
    return r and r[0]


def test_folder_access(space):
    p, t = space
    assert ask(p, "Write", file_path=str(t / "code/inner/new.py")) is None
    assert ask(p, "Read", file_path=str(t / "docs/a.md")) is None
    assert ask(p, "Edit", file_path=str(t / "docs/a.md")) == "deny"
    assert ask(p, "Read", file_path=str(t / "other/a.md")) == "deny"
    assert ask(p, "Read", file_path=str(t / "docs-private/a.md")) == "deny"          # same prefix, other folder
    assert ask(p, "Read", file_path="notes.md") is None and ask(p, "Glob", pattern="**/*.py") is None
    assert ask(p, "Bash", command="ls") == "ask"


def test_ways_around(space):
    p, t = space
    assert ask(p, "Read", file_path=str(t / "code") + "/../other/a.md") == "deny"
    assert ask(p, "Read", file_path=str(t / "OTHER/a.md").upper()) == "deny"
    assert ask(p, "Write", file_path=str(t / "DOCS/a.md").upper()) == "deny"
    assert ask(p, "Glob", pattern=str(t / "other") + "/**/*") == "deny"
    assert ask(p, "Glob", pattern="../../**/*", path=str(t / "code")) == "deny"
    assert ask(p, "Grep", pattern="x", path=str(t / "other")) == "deny"
    assert ask(p, "Write", file_path=str(Path(p) / projects.META)) == "deny"
    assert ask(p, "Write", file_path=str(Path(p) / projects.META) + "::$DATA") == "deny"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(t / "code/link"), str(t / "other")], check=True, capture_output=True)
        assert ask(p, "Read", file_path=str(t / "code/link/a.md")) == "deny"          # a junction out of the folder
        assert ask(p, "Read", file_path="/" + str(t)[0].lower() + str(t)[2:].replace("\\", "/") + "/other/a.md") == "deny"


def test_no_limits_means_no_checks_and_old_projects_still_open(tmp_path):
    p = projects.create(f"Old {tmp_path.name}")["path"]
    (Path(p) / projects.META).write_text(json.dumps({"name": "Old", "folders": [str(tmp_path)]}))
    assert projects.view(p)["folders"] == [{"path": str(tmp_path), "access": "edit"}] and not projects.view(p)["only"]
    assert ask(p, "Bash", command="ls") is None and ask(p, "Write", file_path="C:/x") is None
    assert str(tmp_path) in projects.session_args(p)


def test_pins_and_project_list_over_http(api, tmp_path):
    v = api("POST", "/api/projects", {"op": "create", "name": f"Web {tmp_path.name}", "folders": [str(tmp_path)]}).json
    assert v["folders"][0]["access"] == "edit"
    s = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json
    api("POST", "/api/sessions", {"cwd": str(tmp_path)})
    api("PATCH", f"/api/sessions/{s['id']}", {"pinned": True})
    b = api("GET", "/api/boot").json
    assert b["sessions"][0]["id"] == s["id"] and b["sessions"][0]["pinned"] == 1
    assert v["path"] in [p["path"] for p in b["projects"]]


def test_delete_refuses_anything_but_a_project(api, tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    for path in (str(tmp_path), str(projects.HOME)):
        r = api("POST", "/api/projects", {"op": "delete", "path": path})
        assert r.status >= 400 and "Not a Parachute project" in r.text
    assert (tmp_path / "keep.txt").exists()
