import asyncio
from types import SimpleNamespace

import pytest

from server import sessions
from server.db import Store
from server.hub import Hub


@pytest.fixture
def m(tmp_path):
    db = Store(tmp_path / "t.db")
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path / "a")}, {"id": "two", "name": "Two", "dir": str(tmp_path / "b")}])
    return sessions.Manager(db, Hub(), "claude")


def test_chats_stay_with_their_account(m, tmp_path):
    a = m.create(tmp_path)["id"]
    m.use("two")
    b = m.create(tmp_path)["id"]
    assert m.view(a)["account"] == "main" and m.view(b)["account"] == "two"
    assert m.view(m.parallel(a, keep=False, passage="x")["id"])["account"] == "main"
    m.use("main")
    assert m.view(b)["account"] == "two" and {a, b} <= {r["id"] for r in m.views()}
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
        m.db.update(s.id, account="two")             # moved by hand
        s.status = "working"
        await s.start()
        s.status, s.agents = "idle", {"t": {}}       # an agent still works in the background
        await s.start()
        assert not stopped
        s.agents = {}
        with pytest.raises(InterruptedError):
            await s.start()
        m.db.update(s.id, account="main")
        await s.start()                              # there and back without a message costs nothing
        assert len(stopped) == 1
    asyncio.run(go())


def test_chats_from_before_go_to_whoever_answered_last(m, tmp_path):
    a, b, c = (m.create(tmp_path)["id"] for _ in range(3))
    for sid, who, ts in ((a, "main", 1), (a, "two", 2), (b, "gone", 1)):
        m.db.run("insert into turns values(?,?,?,'chat','haiku',0,0,0,0,0)", sid, ts, who)
    m.db.split()                                     # done already when the store was made
    assert m.view(a)["account"] == "main"
    m.db.run("delete from kv where k='chats_split'")
    m.db.split()
    assert [m.view(x)["account"] for x in (a, b, c)] == ["two", "main", "main"]


def test_a_removed_accounts_chats_can_still_be_continued(m, tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "KEPT", tmp_path / "kept")
    sid = m.create(tmp_path, "two")["id"]
    f = tmp_path / "b" / "projects" / "x" / f"{sid}.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text("{}")
    m.rehome("two")
    f.unlink()
    row = m.db.one("select * from sessions where id=?", sid)
    assert row["account"] == "main" and m.transcript(row) == tmp_path / "kept" / f.name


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


def test_new_chats_start_with_the_autocontinue_that_was_chosen(m, tmp_path):
    first = m.create(tmp_path)["id"]
    m.db.set("autocontinue", True)
    second = m.create(tmp_path)["id"]
    on = lambda i: m.db.one("select autocontinue a from sessions where id=?", i)["a"]
    assert (on(first), on(second)) == (0, 1)                       # a chat keeps what it started with
    m.db.update(second, autocontinue=0)
    assert on(m.parallel(second)["id"]) == 0 and on(m.parallel("new", "words", cwd=str(tmp_path))["id"]) == 1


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
