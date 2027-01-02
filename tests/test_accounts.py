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


def test_accounts_share_one_look_and_one_list(m, tmp_path):
    db = m.db
    db.run("insert into kv values('theme@two','\"old-two\"')")          # from when each account had its own
    db.set("theme", "mains")
    a, b = m.create(tmp_path)["id"], m.create(tmp_path, "two")["id"]
    for who in ("main", "two"):
        m.use(who)
        assert db.settings()["theme"] == "mains" and {r["id"] for r in m.views()} == {a, b} and m.listed(a) and m.listed(b)
    db.set("theme", "new")
    m.use("main")
    assert db.get("theme") == "new"


def test_switching_a_chats_account_keeps_the_chat(api, tmp_path):
    import json
    import sqlite3
    from conftest import DATA
    c = sqlite3.connect(DATA + "/parachute.db", isolation_level=None)
    was = c.execute("select v from kv where k='accounts'").fetchone()
    c.execute("insert or replace into kv values('accounts',?)", (json.dumps([{"id": "main", "name": "Main", "dir": ""}, {"id": "two", "name": "Two", "dir": str(tmp_path / "two")}]),))
    try:
        sid = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json["id"]
        assert api("PATCH", f"/api/sessions/{sid}", {"account": "two"}).json["account"] == "two"
        assert sid in [r["id"] for r in api("GET", "/api/boot").json["sessions"]]
        assert api("PATCH", f"/api/sessions/{sid}", {"account": "gone"}).status == 400
        f = tmp_path / "two" / "projects" / "x" / "22222222-2222-2222-2222-222222222222.jsonl"      # a past conversation of the other account
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"type": "user", "cwd": str(tmp_path), "message": {"content": "an old question"}}), "utf-8")
        past = next(x for x in api("GET", "/api/history").json if x["id"] == f.stem)
        assert past["account"] == "two" and api("POST", "/api/history/open", past).json["account"] == "two"
    finally:
        c.execute("delete from kv where k='accounts'") if not was else c.execute("update kv set v=? where k='accounts'", was)
        c.execute("update sessions set account='main'")
        c.close()


def test_a_switch_during_a_reply_waits_for_its_end(m, tmp_path):
    async def go():
        s = m.get(m.create(tmp_path)["id"])
        s.turn, s.then = True, {"account": "two", "go": False}
        s.set_status("working")
        s.handle({"type": "result", "modelUsage": {}})
        for _ in range(3):
            await asyncio.sleep(0)
        assert m.view(s.id)["account"] == "two"
    asyncio.run(go())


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
    assert out("&account=uA") == 3 and out("&account=uB") == 4 and out("&account=uA,uB") == 7 and out("") >= 7
    hours = api("GET", "/api/usage?days=1&account=uA").json["days"]
    assert [(len(h["day"]), h["output"], h["cost"], h["input"]) for h in hours] == [(13, 3, 1, 1)]
