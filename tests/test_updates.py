"""The Updates page: what GitHub has that this copy lacks, and when it may be installed without an agent."""
import asyncio
import subprocess

import pytest

from server import update

LOG = "# Log\n\n## Features\n\n{}## Adding an entry\n\n### 99. Not one\n"
ONE = "### 1. First (2026-12-29)\nThe start.\n- Files: `a`\n- Commits: `b`\n\n"
TWO = "### 2. Second, better (2027-01-01)\nDoes `this`\nand that.\n- Files: `a`\n\n"


def sh(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(d, **files):
    for name, text in files.items():
        (d / name).write_text(text, "utf-8")
    sh(d, "add", "-A")
    sh(d, "commit", "-qm", "x")
    return sh(d, "rev-parse", "HEAD")


@pytest.fixture
def copies(tmp_path, monkeypatch):
    """What is on GitHub, one feature ahead, and the copy on this computer."""
    hub, here = tmp_path / "hub", tmp_path / "here"
    hub.mkdir()
    sh(hub, "init", "-q", "-b", "main")
    commit(hub, **{".update": LOG.format(ONE), "requirements.txt": "x==1\n", "app.py": "1"})
    sh(tmp_path, "clone", "-q", str(hub), str(here))
    monkeypatch.setattr(update, "ROOT", here)
    monkeypatch.setattr(update, "DATA", tmp_path)
    monkeypatch.setattr(update, "REPO", str(hub))
    monkeypatch.setattr(update, "lock", asyncio.Lock())
    monkeypatch.setattr(update, "running", "")
    return hub, here


def check():
    return asyncio.run(update.check())


def test_a_clean_clone_is_updated_here(copies):
    hub, here = copies
    assert (check()["behind"], check()["new"]) == (0, [])
    new = commit(hub, **{".update": LOG.format(TWO + ONE), "app.py": "2"})
    (here / "mine.txt").write_text("the user's own")
    r = check()
    assert (r["have"], r["behind"], r["why"], r["to"]) == (1, 1, "", new)
    assert r["new"] == [{"n": 2, "version": "", "title": "Second, better", "date": "2027-01-01", "about": "Does this and that."}]
    assert (here / "app.py").read_text() == "1"                               # looking changes nothing
    asyncio.run(update.install(new))
    assert (here / "app.py").read_text() == "2" and (here / "mine.txt").exists() and check()["behind"] == 0


def test_the_version_that_runs_changes_with_the_restart(copies, monkeypatch):
    hub, here = copies
    assert update.newest() == update.version() == "" and check()["version"] == ""          # from before there were versions
    new = commit(hub, **{".update": LOG.format(TWO.replace("2. ", "2. Alpha 0.1: ") + ONE)})
    r = check()
    assert (r["version"], r["new"][0]["version"], r["new"][0]["title"]) == ("", "Alpha 0.1", "Second, better")
    asyncio.run(update.install(new))
    monkeypatch.setattr(update, "waits", lambda: "server")
    assert update.newest() == "Alpha 0.1" and update.version() == ""
    monkeypatch.setattr(update, "waits", lambda: "")
    assert update.version() == "Alpha 0.1"


def test_a_copy_with_work_of_its_own_is_left_to_an_agent(copies):
    hub, here = copies
    new = commit(hub, **{"app.py": "2"})
    (here / "app.py").write_text("mine")
    assert check()["why"] == "changed"
    with pytest.raises(ValueError, match="agent"):
        asyncio.run(update.install(new))
    assert (here / "app.py").read_text() == "mine"
    commit(here, **{"app.py": "mine"})
    assert check()["why"] == "commits"
    sh(here, "switch", "-qc", "other")
    assert check()["why"] == "branch" and "another branch" in check()["agent"]["text"]


def test_only_what_github_has_can_be_installed(copies):
    hub, here = copies
    old = sh(here, "rev-parse", "HEAD")
    commit(hub, **{"app.py": "2"})
    for to in ("main", "--quiet", "0" * 40):
        with pytest.raises((ValueError, RuntimeError)):
            asyncio.run(update.install(to))
    assert sh(here, "rev-parse", "HEAD") == old


def test_packages_come_first_and_a_failure_changes_nothing(copies, monkeypatch):
    hub, here = copies
    new, ran, real = commit(hub, **{"requirements.txt": "x==2\n"}), [], update.run

    async def run(cwd, *argv, **k):
        if "pip" in argv:
            ran.append(open(argv[-1]).read())
            raise RuntimeError("no network")
        return await real(cwd, *argv, **k)
    monkeypatch.setattr(update, "run", run)
    with pytest.raises(RuntimeError, match="no network"):
        asyncio.run(update.install(new))
    assert ran == ["x==2\n"] and (here / "requirements.txt").read_text() == "x==1\n"


def test_a_copy_from_the_zip_goes_by_its_log(copies, tmp_path, monkeypatch):
    hub, _ = copies
    flat = tmp_path / "flat"
    flat.mkdir()
    (flat / ".update").write_text(LOG.format(ONE))
    monkeypatch.setattr(update, "ROOT", flat)
    assert (check()["behind"], check()["why"]) == (0, "")
    commit(hub, **{".update": LOG.format(TWO + ONE)})
    r = check()
    assert (r["behind"], r["why"], [e["n"] for e in r["new"]]) == (1, "zip", [2]) and "ZIP" in r["agent"]["text"]
