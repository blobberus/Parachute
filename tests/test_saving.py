"""Fewer tokens: the rules in the system prompt, what rebuilt a cache, and the summary before it expires."""
import asyncio
import json
import sqlite3
import time
import types
from pathlib import Path

import pytest

from server import projects, saving
from server.db import Store
from server.sessions import Manager

OLD = """
create table kv(k text primary key, v text);
create table sessions(
  id text primary key, title text, cwd text, account text, model text, effort text,
  mode text, lean integer, created real, updated real, archived integer default 0,
  started integer default 0, context integer default 0, window integer default 0,
  resume_path text default '', fork_from text default '', seed text default '', pinned integer default 0,
  autocontinue integer default 0, limit_until real default 0);
create table events(sid text, seq integer, ts real, body text, primary key(sid, seq)) without rowid;
create table turns(sid text, ts real, account text, kind text, model text, input integer, output integer,
  cache_read integer, cache_write integer, cost real);
create table queue(id integer primary key autoincrement, sid text, body text);
create table devices(hash text primary key, name text, created real, seen real, role text default 'full', account text default '', push text default '');
create table peers(id text primary key, name text, url text, token text, account text, added real);
"""


@pytest.fixture
def chat(tmp_path):
    db = Store(tmp_path / "s.db")
    m = Manager(db, types.SimpleNamespace(send=lambda *a, **k: None), "claude")
    m.tell = lambda *a: None
    m.catalog = {"models": [{"value": "opus", "resolvedModel": "claude-opus-x"}, {"value": "haiku", "resolvedModel": "claude-haiku-x"}]}
    s = m.get(m.create(str(tmp_path), model="opus", effort="high")["id"])
    s.asked = []

    async def control(kind, **k):
        s.asked.append(kind)
        return {"side_question": {"response": "The handoff."}, "get_context_usage": {"totalTokens": 30_000, "maxTokens": 1_000_000},
                "get_usage": {"session": {"model_usage": {"claude-opus-x": {"inputTokens": 1, "outputTokens": 10 * len(s.asked), "costUSD": .01 * len(s.asked)}}}}}[kind]

    async def nothing():
        s.proc = types.SimpleNamespace(returncode=None)

    async def stop():
        s.proc, s.stopped = None, True
    s.control, s.start, s.stop, s.stopped = control, nothing, stop, False
    db.update(s.id, window=1_000_000)                        # else its first call asks for it, which needs a running loop
    return s


def call(s, read, write, model="claude-opus-x", short=False):
    k = "ephemeral_5m_input_tokens" if short else "ephemeral_1h_input_tokens"
    s.handle({"type": "stream_event", "event": {"type": "message_start", "message": {"model": model, "usage": {
        "input_tokens": 2, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "cache_creation": {k: write}}}}})


def end(s, **usage):
    s.handle({"type": "result", "model_usage_since_last_result": {"claude-opus-x": {"outputTokens": 5, **usage}}})


def ago(s, seconds, **f):
    s.m.db.update(s.id, called=time.time() - seconds, cached=time.time() - seconds, **f)


def causes(s):
    return [(r["cause"], r["tokens"]) for r in s.m.db.all("select cause, tokens from rebuilds order by ts")]


# ---- the rules ----------------------------------------------------------------
def prompts(argv):
    return [argv[i + 1] for i, x in enumerate(argv) if x == "--append-system-prompt"]


def test_every_chat_gets_the_rules_in_one_flag(chat, tmp_path):
    assert prompts(chat.argv(chat.row)) == [saving.RULES]
    p = projects.create(f"Rules {tmp_path.name}")["path"]
    (Path(p) / "knowledge" / "facts.md").write_text("x")
    chat.m.db.update(chat.id, cwd=p)
    (both,) = prompts(chat.argv(chat.row))
    assert both.startswith(saving.RULES) and "facts.md" in both and "belongs to the project" in both
    chat.m.db.set("save_tokens", False)
    (only,) = prompts(chat.argv(chat.row))
    assert saving.RULES not in only and "facts.md" in only
    chat.m.db.update(chat.id, cwd=str(tmp_path))
    assert not prompts(chat.argv(chat.row))


def test_the_rules_are_short_and_never_change():
    assert len(saving.RULES) < 640 and not any(c.isdigit() for c in saving.RULES)


def test_a_project_with_nothing_to_say_adds_no_prompt(tmp_path):
    p = projects.create(f"Bare {tmp_path.name}")["path"]
    assert projects.session_args(p) == [] and projects.session_args(p, "R") == ["--append-system-prompt", "R"]


def test_compaction_limit_is_left_to_claude_code_unless_set(chat):
    assert "--autocompact" not in chat.argv(chat.row)
    chat.m.db.set("autocompact", 200_000)
    a = chat.argv(chat.row)
    assert a[a.index("--autocompact") + 1] == "233000"
    chat.m.db.set("autocompact", 5)                                  # below what the CLI takes
    assert "--autocompact" not in chat.argv(chat.row)


# ---- what rebuilt the cache -----------------------------------------------------
def test_rebuild_causes(chat):
    async def run():
        call(chat, 10_000, 12_000)
        call(chat, 22_000, 40_000)                                       # a big tool result is no rebuild
        end(chat)
        assert causes(chat) == [("first", 12_000)]
        ago(chat, 3000)
        call(chat, 62_000, 100)                                          # under an hour
        ago(chat, 3700)
        call(chat, 10_000, 52_300)
        call(chat, 0, 62_500, "claude-haiku-x")
        call(chat, 62_400, 300, "claude-haiku-x[1m]")                    # the same model under its longer name
        call(chat, 20_000, 42_900, "claude-haiku-x")
        end(chat)
        assert causes(chat)[1:] == [("idle", 52_102), ("model", 62_302), ("other", 42_702)]
        r = chat.m.db.events(chat.id)[-1]
        assert (r["calls"], [x["cause"] for x in r["rebuilt"]]) == (5, ["idle", "model", "other"])
    asyncio.run(run())


def test_expiry_counts_before_a_switch_of_model(chat):
    call(chat, 0, 50_000)
    ago(chat, 4000)
    call(chat, 0, 50_000, "claude-haiku-x")
    assert causes(chat)[-1][0] == "idle"


def test_a_short_lived_cache_expires_after_five_minutes(chat):
    call(chat, 0, 50_000, short=True)
    assert chat.row["cache_ttl"] == 300
    ago(chat, 400)
    call(chat, 0, 50_000, short=True)
    assert causes(chat)[-1][0] == "idle"


def test_compaction(chat):
    async def run():
        call(chat, 0, 100_000)
        end(chat, cacheCreationInputTokens=100_000)
        chat.handle({"type": "system", "subtype": "compact_boundary", "compact_metadata": {}})
        end(chat, cacheReadInputTokens=100_000, inputTokens=1900)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert chat.row["compacted"] == 1 and chat.row["context"] == 30_000     # asked, as no call has shown it
        assert causes(chat) == [("first", 100_000)]                             # it read a warm cache
        call(chat, 11_000, 19_000)
        end(chat)
        assert causes(chat)[1:] == [("compact", 19_000)] and not chat.row["compacted"]
        ago(chat, 5000, context=100_000)
        chat.handle({"type": "system", "subtype": "compact_boundary", "compact_metadata": {}})
        end(chat, cacheCreationInputTokens=100_000, inputTokens=1900)
        assert causes(chat)[-1] == ("idle", 100_000)                            # the compaction had to store it all first
    asyncio.run(run())


def test_calls_of_agents_are_counted_apart_and_do_not_keep_the_chat_warm(chat):
    call(chat, 0, 20_000)
    ago(chat, 1000)
    was = chat.row["cached"]
    for mid in ("m1", "m1", "m2"):
        chat.handle({"type": "assistant", "parent_tool_use_id": "t", "message": {"id": mid, "usage": {"input_tokens": 1}, "content": [{"type": "text", "text": "x"}]}})
    assert chat.row["cached"] == was
    end(chat)
    t = chat.m.db.one("select * from turn_info")
    assert (t["effort"], t["calls"], t["agent_calls"]) == ("high", 1, 2)
    assert t["ts"] == chat.m.db.one("select ts from turns")["ts"] and not chat.calls and not chat.agent_calls


def test_another_account_cannot_read_the_cache(chat, tmp_path):
    chat.m.db.set("accounts", [{"id": "main", "name": "Main", "dir": ""}, {"id": "two", "name": "Two", "dir": str(tmp_path)}])
    call(chat, 0, 50_000)
    asyncio.run(chat.configure(account="two"))
    assert chat.row["cached"] == 0
    call(chat, 0, 50_000)
    assert causes(chat)[-1][0] == "other"


# ---- the summary --------------------------------------------------------------
@pytest.fixture
def idle(chat):
    call(chat, 0, 150_000)
    end(chat)
    ago(chat, 51 * 60, started=1)
    return chat


def test_a_big_idle_chat_is_due(idle):
    assert idle.m.summaries_due() == [idle.id]


@pytest.mark.parametrize("f", [{"context": 99_000}, {"archived": 1}, {"started": 0}, {"compacted": 1}, {"cache_ttl": 300}, {"limit_until": time.time() + 9999}])
def test_not_due_by_its_record(idle, f):
    idle.m.db.update(idle.id, **f)
    assert not idle.m.summaries_due()


@pytest.mark.parametrize("minutes, due", [(49, False), (50.1, True), (56.9, True), (57.1, False), (70, False)])
def test_due_only_while_the_cache_is_warm(idle, minutes, due):
    ago(idle, minutes * 60)
    assert bool(idle.m.summaries_due()) == due


@pytest.mark.parametrize("what", ["turn", "agent", "request", "queue", "off"])
def test_not_while_anything_is_open(idle, what):
    if what == "turn":
        idle.turn = True
    elif what == "agent":
        idle.agents["a"] = {}
    elif what == "request":
        idle.perms["r"] = {}
    elif what == "queue":
        idle.m.enqueue(idle.id, {"text": "x", "images": [], "refs": []})
    else:
        idle.m.db.set("summaries", False)
    assert not idle.m.summaries_due()


def test_one_summary_for_an_idle_period(idle):
    before = len(idle.m.db.events(idle.id))
    asyncio.run(idle.m.summarise())
    assert idle.row["summary"] == "The handoff." and idle.stopped and len(idle.m.db.events(idle.id)) == before
    v = idle.m.view(idle.id)
    assert v["summary_at"] and "summary" not in v
    assert idle.m.db.one("select output from turns where kind='summary'")["output"] == 20          # only what it cost itself
    idle.m.db.update(idle.id, cached=time.time() - 51 * 60)                                        # idle for another hour
    assert not idle.m.summaries_due()
    call(idle, 150_000, 100)                                                                       # the user went on
    assert not idle.m.view(idle.id)["summary_at"]
    ago(idle, 51 * 60)
    assert idle.m.summaries_due() == [idle.id]


def test_a_failed_summary_is_not_tried_again(idle):
    async def fails(kind, **k):
        raise RuntimeError("offline")
    idle.control = fails
    asyncio.run(idle.m.summarise())
    assert not idle.m.view(idle.id)["summary_at"] and not idle.m.summaries_due() and idle.stopped


def test_a_summary_is_dropped_when_the_user_writes_meanwhile(idle):
    real = idle.control

    async def slow(kind, **k):
        if kind == "side_question":
            idle.turn = True
            call(idle, 150_000, 500)
        return await real(kind, **k)
    idle.control = slow
    asyncio.run(idle.m.summarise())
    assert not idle.m.view(idle.id)["summary_at"] and not idle.stopped


def test_usage_booked_for_a_summary_is_not_counted_twice(idle):
    async def run():
        idle.booked = {"claude-opus-x": {"outputTokens": 40, "costUSD": .5}}
        end(idle, outputTokens=100, costUSD=.75)
        t = idle.m.db.all("select output, cost from turns where kind='chat' order by ts")[-1]
        assert (t["output"], t["cost"]) == (60, .25) and not idle.booked
    asyncio.run(run())


def test_a_new_chat_from_the_summary_leaves_the_original(idle):
    asyncio.run(idle.m.summarise())
    was, n = idle.row, len(idle.m.db.events(idle.id))
    new = idle.m.fresh(idle.id, "haiku")
    r = idle.m.db.one("select * from sessions where id=?", new["id"])
    assert "The handoff." in r["seed"] and (r["model"], r["effort"], r["context"], r["started"]) == ("haiku", "high", 0, 0)
    assert idle.row == was and len(idle.m.db.events(idle.id)) == n
    call(idle, 150_000, 100)
    with pytest.raises(ValueError):
        idle.m.fresh(idle.id)


def test_a_side_question_after_expiry_is_a_rebuild(idle):
    asyncio.run(idle.side("What now?"))
    assert len(causes(idle)) == 1 and time.time() - idle.row["cached"] < 5       # warm: it only started the hour again
    ago(idle, 4000)
    asyncio.run(idle.side("And now?"))
    assert causes(idle)[-1] == ("idle", 150_002)


# ---- the database -------------------------------------------------------------
def test_an_older_database_keeps_everything(tmp_path):
    f = tmp_path / "old.db"
    c = sqlite3.connect(f)
    c.executescript(OLD)
    c.execute("insert into sessions(id,title,cwd,account,model,effort,mode,lean,created,updated,started,context) values('a','Old','C:/','main','opus','high','plan',1,1,1000,1,5000)")
    c.execute("insert into sessions(id,title,cwd,account,model,effort,mode,lean,created,updated) values('b','New','C:/','main','opus','','plan',1,1,1000)")
    c.execute("insert into turns values('a',5,'main','chat','m',1,2,3,4,.5)")
    c.execute("insert into events values('a',1,5,?)", (json.dumps({"t": "user", "text": "hi"}),))
    c.execute("insert into queue(sid,body) values('b','{}')")
    c.execute("insert into kv values('theme','\"mine\"')")
    c.commit()
    c.row_factory = sqlite3.Row
    read = lambda: {t: [dict(r) for r in c.execute(f"select * from {t} order by 1, 2")] for t in ("sessions", "events", "turns", "queue")}
    was = read()
    for _ in range(2):                                               # and the second start changes nothing more
        db = Store(f)
        now = read()
        assert all(now[t] == was[t] for t in ("events", "turns", "queue"))
        for a, b in zip(was["sessions"], now["sessions"]):
            assert a.items() <= b.items()
        assert [(r["called"], r["cached"]) for r in now["sessions"]] == [(1000, 1000), (0, 0)] and db.get("theme") == "mine"
    db.add_turn("a", "main", "chat", {"m": {"outputTokens": 1}}, ("low", 3, 1))
    assert db.totals("a")["output"] == 3 and db.get("save_tokens") is True and db.get("autocompact") == 0


def test_usage_shows_calls_and_rebuilds(api):
    from conftest import DATA
    c = sqlite3.connect(Path(DATA) / "parachute.db")
    now = time.time()
    c.execute("insert into turn_info values('x',?,'main','high',4,2)", (now,))
    c.executemany("insert into rebuilds values('x',?,'main','m',?,?)", [(now, "idle", 1000), (now, "idle", 500), (now, "model", 700)])
    c.commit()
    u = api("GET", "/api/usage?days=7&account=main").json
    assert next(e for e in u["efforts"] if e["effort"] == "high") == {"effort": "high", "n": 1, "calls": 4, "agent_calls": 2}
    assert [(r["cause"], r["n"], r["tokens"]) for r in u["rebuilds"]] == [("idle", 2, 1500), ("model", 1, 700)]


def test_settings_and_fresh_over_http(api, tmp_path):
    assert api("PATCH", "/api/settings", {"save_tokens": False, "summaries": False, "autocompact": 150000}).json["autocompact"] == 150000
    api("PATCH", "/api/settings", {"save_tokens": True, "summaries": True, "autocompact": 0})
    s = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json
    assert s["summary_at"] == 0 and "summary" not in s
    assert api("POST", f"/api/sessions/{s['id']}/fresh", {}).status == 400


def test_the_size_of_the_context_is_known_during_the_first_turn(chat):
    async def first():
        chat.m.db.update(chat.id, window=0)
        call(chat, 0, 20_000)
        await asyncio.sleep(.01)
        call(chat, 20_000, 500)
        await asyncio.sleep(.01)
    asyncio.run(first())
    assert chat.row["window"] == 1_000_000 and chat.asked == ["get_context_usage"]
    chat.m.db.set("autocompact", 200_000)                    # the CLI would answer with this, and the result with the real size
    asyncio.run(first())
    assert chat.row["window"] == 0 and len(chat.asked) == 1
