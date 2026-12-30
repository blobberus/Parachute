import asyncio
from types import SimpleNamespace

import pytest

from server import sessions
from server.db import Store


@pytest.fixture
def m(tmp_path):
    db = Store(tmp_path / "t.db")
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path / "a")}, {"id": "two", "name": "Two", "dir": str(tmp_path / "b")}])
    return sessions.Manager(db, SimpleNamespace(send=lambda **k: None), "claude")


def test_switch_moves_every_chat_but_those_with_their_own(m, tmp_path):
    a, b = m.create(tmp_path)["id"], m.create(tmp_path, "two")["id"]
    assert m.view(a)["account"] == "main" and m.view(b)["own"] == 1
    m.use("two")
    assert m.view(a)["account"] == "two" and m.view(m.create(tmp_path)["id"])["account"] == "two"
    m.use("main")
    assert m.view(a)["account"] == "main" and m.view(b)["account"] == "two"
    with pytest.raises(ValueError):
        m.use("gone")
    assert m.account == "main"


def test_running_work_is_left_alone(m, tmp_path):
    """The old process finishes its reply; only an idle one is replaced."""
    s = m.get(m.create(tmp_path)["id"])
    stopped = []

    async def stop():
        stopped.append(1)
        raise InterruptedError                       # far enough: a new process would start next

    async def go():
        s.proc, s.ran_as, s.stop = SimpleNamespace(returncode=None), "main", stop
        m.use("two")
        s.status = "working"
        await s.start()
        s.status, s.agents = "idle", {"t": {}}       # an agent still works in the background
        await s.start()
        assert not stopped
        s.agents = {}
        with pytest.raises(InterruptedError):
            await s.start()
        m.use("main")
        await s.start()                              # there and back without a message costs nothing
        assert len(stopped) == 1
    asyncio.run(go())


def test_usage_is_booked_to_the_account_that_answered(m, tmp_path):
    s = m.get(m.create(tmp_path)["id"])
    s.ran_as = "main"
    m.use("two")
    s.result({"modelUsage": {"haiku": {"outputTokens": 5, "costUSD": 1}}})
    assert m.db.one("select account from turns")["account"] == "main"


def test_newest_copy_of_a_conversation_wins(m, tmp_path):
    import os
    sid = m.create(tmp_path)["id"]
    files = []
    for n, d in enumerate(("a", "b")):
        f = tmp_path / d / "projects" / "x" / f"{sid}.jsonl"
        f.parent.mkdir(parents=True)
        f.write_text("{}")
        os.utime(f, (1000 + n, 1000 + n))
        files.append(f)
    m.db.update(sid, resume_path=str(files[0]))
    assert m.transcript(m.db.one("select * from sessions where id=?", sid)) == files[1]


def test_unknown_account_is_refused(api):
    assert api("POST", "/api/accounts/nope/use", {}).status >= 400
    assert api("PATCH", "/api/settings", {"account": "nope"}).status >= 400
    assert api("GET", "/api/boot").json["settings"]["account"] == "main"


def test_each_account_keeps_its_own_settings(m, tmp_path):
    db = m.db
    db.set("theme", "one")
    db.adopt("two")
    m.use("two")
    assert db.get("theme") == "one"                  # starts as a copy
    db.set("theme", "other")
    db.set("model", "haiku")
    db.set("recent_folders", ["x"])                  # belongs to the computer
    m.use("main")
    assert db.get("theme") == "one" and db.get("model") != "haiku" and db.get("recent_folders") == ["x"]
    assert m.view(m.create(tmp_path, "two")["id"])["model"] == "haiku"
    db.set("theme", "third")
    m.use("two")
    assert db.settings()["theme"] == "other"
    db.forget("two")
    assert not db.all("select k from kv where k like '%@two'")


def test_usage_is_counted_per_account(api):
    import sqlite3
    import time
    from conftest import DATA
    c = sqlite3.connect(DATA + "/parachute.db", isolation_level=None)
    for a, n in (("uA", 3), ("uB", 4)):
        c.execute("insert into turns values('',?,?,'ask','haiku',1,?,0,0,1)", (time.time(), a, n))
    c.close()
    out = lambda q: sum(x["output"] for x in api("GET", "/api/usage?days=7" + q).json["days"])
    assert out("&account=uA") == 3 and out("&account=uB") == 4 and out("") >= 7
