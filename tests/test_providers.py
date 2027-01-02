"""Chats held with ChatGPT and Gemini, and moving between providers, against stand-in programs (fake_provider.py)."""
import asyncio
import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from server import acp, codex, projects, providers, recall, sessions, window
from server.bridge import command, edit
from server.db import Store
from server.hub import Hub

ARGV = sessions.Session.argv
FAKE = str(Path(__file__).with_name("fake_provider.py"))


@pytest.fixture
def m(tmp_path, monkeypatch):
    db = Store(tmp_path / "t.db")
    (tmp_path / "work").mkdir()
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path / "a")}, {"id": "two", "name": "Two", "dir": str(tmp_path / "b")}])
    db.set("logins", {"chatgpt": [{"id": "main", "name": "Home", "dir": ""}, {"id": "w", "name": "Work", "dir": str(tmp_path / "cx")}],
                      "gemini": [{"id": "main", "name": "Google", "dir": ""}]})
    db.set("save_tokens", False)
    log = str(tmp_path / "log")
    monkeypatch.setattr(recall, "FOLDER", tmp_path / "recall")
    began = []

    def argv(s, row):
        """What the real program would be started with is kept, and the transcript it would write is made."""
        began.append(ARGV(s, row))
        (tmp_path / "a" / "projects" / "x").mkdir(parents=True, exist_ok=True)
        (tmp_path / "a" / "projects" / "x" / f"{row['claude_id'] or s.id}.jsonl").touch()
        return [sys.executable, FAKE, "claude", log]
    monkeypatch.setattr(sessions.Session, "argv", argv)
    monkeypatch.setattr(providers.Providers, "argv", lambda s, p, lean=True: [sys.executable, FAKE, p, log])
    monkeypatch.setattr(providers, "find", lambda p: sys.executable)
    m = sessions.Manager(db, Hub(), "claude")
    m.providers.known = {p: {"ready": True, "models": [{"value": v, "displayName": n, "supportedEffortLevels": ["low", "medium"], "default": True}]}
                         for p, v, n in (("chatgpt", "gpt-big", "GPT-Big"), ("gemini", "gemini-pro", "Gemini Pro"))}
    m.told, m.began = [], began
    m.tell = lambda *a: m.told.append(a[-1])
    m.log = lambda: [json.loads(x) for x in (Path(log).read_text("utf-8") if Path(log).exists() else "").splitlines(True) if x.endswith("\n")]
    m.full = lambda p, on=True: Path(f"{log}.{p}.full").touch() if on else Path(f"{log}.{p}.full").unlink()
    m.work = str(tmp_path / "work")
    return m


def run(m, go):
    async def all_():
        try:
            await asyncio.wait_for(go(), 25)
        finally:
            m.queue.clear()                                             # or the end of one turn would start the next
            for s in m.open.values():
                s.then = None
                await s.stop()
                if s.reader:
                    await asyncio.wait_for(s.reader, 10)
    asyncio.run(all_())


async def until(what, t=10):
    end = time.time() + t
    while not what():
        assert time.time() < end, "waited too long"
        await asyncio.sleep(0.01)


async def say(s, text):
    n = len([e for e in s.m.db.events(s.id, limit=999) if e["t"] == "result"])
    await s.send(text)
    await until(lambda: s.status == "idle" and len([e for e in s.m.db.events(s.id, limit=999) if e["t"] == "result"]) > n)


def texts(s, t="text"):
    return [e["text"] for e in s.m.db.events(s.id, limit=999) if e["t"] == t]


def sent(m, who=None):
    return [x["text"] for x in m.log() if "text" in x and who in (None, x["who"])]


def test_local_default_switch_stream_history_and_account_totals(m, monkeypatch):
    from server import local_models
    seen = []

    async def generate(model, messages):
        seen.append((model, messages))
        yield {"progress": .5}
        yield {"progress": 1}
        yield {"text": "A"}
        yield {"text": " reply"}
        yield {"tokens": 2}

    monkeypatch.setattr(local_models, "generate", generate)
    monkeypatch.setattr(local_models, "reason", lambda model: "")
    m.db.set("provider", "local")
    m.db.set("models", {"local": {"model": "local:first"}})

    async def go():
        s = m.get(m.create(m.work)["id"])
        c = m.hub.add("desktop")
        c.watch.add(s.id)
        assert s.row["provider"] == "local" and s.row["model"] == "local:first"
        await s.configure(provider="claude")
        await s.configure(provider="local")
        await s.wake()
        assert not seen and not m.began
        await say(s, "first")
        events = [json.loads(c.q.get_nowait()) for _ in range(c.q.qsize())]
        assert [e["progress"] for e in events if e["ch"] == "local_progress"] == [.5, 1]
        assert [e["d"] for e in events if "d" in e and e["ch"] == "live"] == ["A", " reply"]
        await s.configure(provider="local", model="local:second")
        await say(s, "second")
        assert seen[-1] == ("local:second", [{"role": "user", "content": "first"}, {"role": "assistant", "content": "A reply"},
                                             {"role": "user", "content": "second"}])
        other = m.get(m.create(m.work, "two", model="local:first")["id"])
        await say(other, "private")
        assert seen[-1][1] == [{"role": "user", "content": "private"}]
        assert m.db.local_usage("main") == {"local:first": 2, "local:second": 2}
        assert m.db.local_usage("two") == {"local:first": 2}
        assert not m.log() and not m.began
        await s.configure(provider="claude")
        assert s.row["provider"] == "claude" and not s.row["model"].startswith("local:")
        await s.send("stale private prompt", expected_local="local:second")
        assert not m.began
        await say(s, "public question")
        assert sent(m, "claude") == ["public question"]
    run(m, go)


def test_local_blocks_low_memory_and_cancels_without_subscription_fallback(m, monkeypatch):
    from server import local_models
    closed = []

    async def generate(model, messages):
        try:
            yield {"text": "Partial"}
            await asyncio.sleep(60)
        finally:
            closed.append(True)

    monkeypatch.setattr(local_models, "generate", generate)
    monkeypatch.setattr(local_models, "reason", lambda model: "Not enough RAM.")

    async def go():
        s = m.get(m.create(m.work, model="local:one")["id"])
        await s.send("blocked")
        assert texts(s, "notice") == ["Not enough RAM."] and not texts(s, "user") and not s.proc
        monkeypatch.setattr(local_models, "reason", lambda model: "")
        await s.send("go")
        await until(lambda: s.live.get("text") == "Partial")
        with pytest.raises(ValueError):
            await s.configure(provider="claude")
        await s.interrupt()
        await until(lambda: s.status == "idle")
        assert closed and texts(s) == ["Partial"] and not m.began
    run(m, go)


def test_a_chat_goes_round_all_providers_and_each_hears_what_it_missed(m):
    async def go():
        s = m.get(m.create(m.work)["id"])
        await say(s, "the word is plum")
        assert sent(m) == ["the word is plum"]                          # a chat that stays with Claude is sent as before
        m.db.update(s.id, context=777, cached=5)
        await s.configure(provider="chatgpt")
        row = m.view(s.id)
        assert (row["provider"], row["login"], row["model"], row["effort"], row["context"]) == ("chatgpt", "main", "gpt-big", "medium", 0)
        await say(s, "what was it?")
        got = sent(m, "chatgpt")[-1]
        assert got.startswith("<conversation_so_far>") and "USER: the word is plum" in got and "CLAUDE: claude heard" in got and got.endswith("\n\nwhat was it?")
        assert texts(s)[-1] == "chatgpt heard: what was it?" and m.view(s.id)["context"] == 107
        await say(s, "more")
        assert sent(m, "chatgpt")[-1] == "more"                         # told once
        await s.configure(provider="gemini")
        await say(s, "hello")
        got = sent(m, "gemini")[-1]
        assert "CHATGPT: chatgpt heard: more" in got and got.endswith("hello") and texts(s)[-1] == "gemini heard: hello"
        await s.configure(provider="claude")
        assert m.view(s.id)["context"] == 777                           # its cache may still be warm
        await say(s, "back")
        got = sent(m, "claude")[-1]
        assert "GEMINI: gemini heard: hello" in got and "plum" not in got.split("USER: what was it?")[0]       # Claude was there for that
        await s.configure(provider="chatgpt")
        await say(s, "again")
        calls = [x for x in m.log() if x.get("call", "").startswith("thread/")]
        assert calls[-1]["call"] == "thread/resume" and calls[-1]["thread"]
        got = sent(m, "chatgpt")[-1]
        assert "USER: back" in got and "what was it?" not in got
        turned = [e for e in m.db.events(s.id, limit=999) if e["t"] == "turned"]
        assert [t["provider"] for t in turned] == ["chatgpt", "gemini", "claude", "chatgpt"]
        costs = [e["cost"] for e in m.db.events(s.id, limit=999) if e["t"] == "result"]
        assert costs[0] == 0.01 and costs[1] is None                    # the stand-in's model has no price
        t = m.db.one("select * from turns where account like 'gemini:%'")
        assert (t["input"], t["cache_read"], t["output"]) == (40, 600, 10)       # cached input apart, thinking within the output
    run(m, go)


@pytest.mark.parametrize("how", ["summary", "branch", "clear"])
def test_claude_comes_to_a_chat_that_another_provider_began(m, how):
    """Made for Claude and switched before its first answer: there is no transcript to resume."""
    async def go():
        s = m.get(m.create(m.work)["id"])
        if how == "summary":
            m.db.update(s.id, seed="<summary>plum</summary>")
            m.db.add_event(s.id, {"t": "text", "text": "plum"})
        else:
            await say(s, "plum")
            if how == "branch":
                s = m.get(m.parallel(s.id)["id"])
            else:
                await s.clear()
        await s.configure(provider="chatgpt")
        await say(s, "the word is fig")
        await s.configure(provider="claude")
        await say(s, "which word?")
        got = sent(m, "claude")[-1]
        assert "--session-id" in m.began[-1] and "--resume" not in m.began[-1]
        assert "USER: the word is fig" in got and got.endswith("which word?") and ("plum" in got) == (how != "clear")
        await s.stop()
        await s.reader
        await say(s, "and now?")                                        # from here on it has one
        assert "--resume" in m.began[-1] and sent(m, "claude")[-1] == "and now?"
    run(m, go)


def test_a_transcript_that_is_gone_is_replaced_by_the_record(m):
    async def go():
        s = m.get(m.create(m.work)["id"])
        await say(s, "the word is plum")
        await s.stop()
        await s.reader
        m.transcript(s.row).unlink()
        b = m.get(m.parallel(s.id)["id"])                               # a parallel chat of it is told the same
        for x in (s, b):
            await say(x, "which word?")
            got = sent(m, "claude")[-1]
            assert "--session-id" in m.began[-1] and "--resume" not in m.began[-1]
            assert "USER: the word is plum" in got and got.endswith("which word?")
    run(m, go)


def test_permissions_plan_and_edits_with_chatgpt(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        await s.send("RUN")
        await until(lambda: s.perms)
        rid, a = next(iter(s.perms.items()))
        assert (a["tool"], a["input"]) == ("PowerShell", {"command": "echo hi"}) and s.status == "waiting"
        s.answer(rid, True)
        await until(lambda: s.status == "idle")
        assert any(x.get("decision") == "accept" for x in m.log())
        await s.configure(mode="acceptEdits")
        await say(s, "EDIT")                                            # in the chat's folder: not asked
        ev = next(e for e in m.db.events(s.id, limit=99) if e["t"] == "tool" and e["name"] == "Edit")
        assert ev["input"]["old_string"] == "old" and ev["input"]["new_string"] == "new"
        await s.configure(mode="plan")
        await s.send("think")
        await until(lambda: s.perms)
        rid, a = next(iter(s.perms.items()))
        assert a["tool"] == "ExitPlanMode" and a["input"]["plan"] == "1. do it"
        s.answer(rid, True)
        await until(lambda: s.status == "idle" and texts(s)[-1:] == ["chatgpt heard: Implement the plan."])
        assert m.view(s.id)["mode"] == "manual"
    run(m, go)


def test_gemini_asks_and_a_refusal_reaches_it(m):
    async def go():
        s = m.get(m.create(m.work, provider="gemini", model="gemini-flash")["id"])
        await s.send("RUN")
        await until(lambda: s.perms)
        rid, a = next(iter(s.perms.items()))
        assert a["input"]["command"] == "echo hi"
        s.answer(rid, False)
        await until(lambda: s.status == "idle")
        log = m.log()
        assert any(x.get("decision") == "n" for x in log) and any(x.get("set") == "gemini-flash" for x in log)
        assert f"/mcp/{m.key}/{s.id}" in next(x["mcp"] for x in log if x.get("mcp"))
        assert [x["value"] for x in m.providers.known["gemini"]["models"]] == ["gemini-pro", "gemini-flash"]
    run(m, go)


def test_stopping(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        await s.send("SLOW")
        await until(lambda: s.status == "working" and s.proc.turn)
        await s.interrupt()
        await until(lambda: s.status == "idle")
    run(m, go)


@pytest.mark.parametrize("p", ["claude", "chatgpt", "gemini"])
def test_a_refused_message_waits_and_can_be_changed(m, p):
    async def go():
        s = m.get(m.create(m.work, provider=p)["id"])
        m.full(p)
        await s.send("first try")
        await until(lambda: m.queue.get(s.id))
        q = m.view(s.id)["queue"]
        assert [x["text"] for x in q] == ["first try"] and m.view(s.id)["limit_until"] > time.time() and s.status == "idle"
        assert "unsent" in [e["t"] for e in m.db.events(s.id, limit=99)]
        await s.send("and this")                                        # not refused again: it waits too
        assert [x["text"] for x in m.view(s.id)["queue"]] == ["first try", "and this"] and len(sent(m)) == 1
        m.unqueue(s.id, q[0]["id"])                                     # taken back to the bar, changed, sent
        m.full(p, False)
        m.db.update(s.id, limit_until=time.time() - 60, autocontinue=1)
        await m.carry_on()                                              # nothing was cut off, so only what waits goes
        await until(lambda: s.status == "idle" and len(sent(m)) == 2)
        assert sent(m)[-1].endswith("and this") and not m.view(s.id)["queue"]
    run(m, go)


def test_autocontinue_goes_on_with_cut_off_work_then_the_rest(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        await say(s, "start")
        s.sent = None
        m.db.add_event(s.id, {"t": "user", "text": "long work"})
        s.turn = True
        s.set_status("working")
        s.handle({"type": "result", "is_error": True, "result": "limit", "limited": True})      # after it had begun to answer
        await s.send("later")
        assert [x["text"] for x in m.view(s.id)["queue"]] == ["later"]
        m.db.update(s.id, limit_until=time.time() - 60, autocontinue=1)
        await m.carry_on()
        await until(lambda: len(sent(m)) == 3 and s.status == "idle")
        assert sent(m)[-2:] == [sessions.CONTINUE, "later"]
    run(m, go)


def test_at_a_limit_the_words_switch_the_chat(m):
    async def go():
        s = m.get(m.create(m.work)["id"])
        await say(s, "hello")
        m.full("claude")
        await s.send("do the work")
        await until(lambda: m.queue.get(s.id))
        await s.send("Please switch to ChatGPT and pick up where you left off")
        await until(lambda: len(sent(m, "chatgpt")) >= 2 and s.status == "idle")
        assert m.view(s.id)["provider"] == "chatgpt" and not m.view(s.id)["queue"] and not m.view(s.id)["limit_until"]
        assert "USER: hello" in sent(m, "chatgpt")[0]
        assert any(t.endswith("do the work") for t in sent(m, "chatgpt"))
    run(m, go)


QUOTA = "\n\u26a0 Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 4h11m30s.\n"


@pytest.mark.parametrize("text", ["build it", "build HALF"])
def test_a_quota_gemini_only_writes_about_is_a_limit(m, text):
    async def go():
        s = m.get(m.create(m.work, provider="gemini")["id"])
        m.full("gemini")
        Path(str(Path(m.work).parent / "log") + ".gemini.full").write_text(QUOTA, "utf-8")
        await say(s, text)
        assert abs(m.view(s.id)["limit_until"] - time.time() - (4 * 3600 + 11 * 60 + 30)) < 30
        assert "quota reached" in next(e for e in m.db.events(s.id, limit=99) if e["t"] == "result")["text"]
        assert texts(s) == (["half of it"] if "HALF" in text else [])
        assert [x["text"] for x in m.view(s.id)["queue"]] == ([] if "HALF" in text else [text])
        m.db.update(s.id, limit_until=0, fallback=json.dumps({"provider": "chatgpt", "login": "main"}))
        if "HALF" in text:
            await s.send(text)
        else:
            s.next()
        await until(lambda: sent(m, "chatgpt") and s.status == "idle")
        assert m.view(s.id)["provider"] == "chatgpt" and not m.view(s.id)["queue"] and not m.view(s.id)["limit_until"]
        assert sent(m, "chatgpt")[-1].endswith(sessions.CONTINUE if "HALF" in text else text)
    run(m, go)


def test_a_reply_about_a_quota_is_no_limit():
    for s in ("It says \"\u26a0 Individual quota reached.\" and stops.", QUOTA + "That is the text to look for.", "The quota was reached.", "> " + QUOTA.strip()):
        assert not acp.SPENT.search(s), s
    assert acp.SPENT.search("Done so far." + QUOTA) and acp.SPENT.search("\u26a0\ufe0f Model quota reached.")
    assert acp.lifts("Resets in 2d3h.") - time.time() > 2 * 86400 and acp.lifts("Quota exceeded (429)") == 0


@pytest.mark.parametrize("text,to", [
    ("switch to chatgpt", {"provider": "chatgpt"}), ("use my work account and go on", {"login": "w", "provider": "chatgpt"}),
    ("continue with Two", {"account": "two"}), ("go on with gemini please", {"provider": "gemini"}), ("fix the gemini parser", None),
    ("continue", None), ("switch the lights to blue", None), ("explain what chatgpt is", None)])
def test_what_counts_as_asking_for_a_switch(m, text, to):
    assert m.wish(text, m.db.one("select * from sessions where id=?", m.create(m.work)["id"])) == to


def test_a_set_way_out_is_taken_at_the_limit(m):
    async def go():
        s = m.get(m.create(m.work)["id"])
        window.call(s, {"open": "switch", "provider": "chatgpt", "account": "work", "when": "limit"})
        assert m.view(s.id)["fallback"] == {"provider": "chatgpt", "login": "w"}
        m.full("claude")
        await s.send("build it")
        await until(lambda: sent(m, "chatgpt") and s.status == "idle")
        x = next(x for x in m.log() if x["who"] == "chatgpt" and "text" in x)
        assert x["text"] == "build it" and x["home"].endswith("cx") and m.view(s.id)["login"] == "w" and not m.view(s.id)["fallback"]
    run(m, go)


def test_the_model_can_move_the_chat_when_its_reply_ends(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        await s.send("SLOW")
        await until(lambda: s.status == "working" and s.proc.turn)
        assert "ChatGPT" not in window.call(s, {"open": "switch", "provider": "claude"})
        assert m.view(s.id)["then"] == {"provider": "claude"} and m.view(s.id)["provider"] == "chatgpt"
        await s.send("next")                                            # waits, and is answered by the other one
        await s.interrupt()
        await until(lambda: sent(m, "claude") and s.status == "idle")
        assert m.view(s.id)["provider"] == "claude" and sent(m, "claude")[0].endswith("next")
        for bad in ({"provider": "grok"}, {"account": "nobody"}, {"model": "zzz"}, {}):
            with pytest.raises(ValueError):
                window.call(s, {"open": "switch", **bad})
    run(m, go)


def test_logins_switch_within_a_provider(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt", effort="low")["id"])
        await say(s, "one")
        await s.configure(login="w")
        assert m.view(s.id)["effort"] == "low"
        await say(s, "two")
        x = [x for x in m.log() if "text" in x]
        assert (x[0]["home"], x[1]["home"][-2:]) == ("", "cx") and "USER: one" in x[1]["text"] and "CHATGPT" in x[1]["text"] or "ASSISTANT" in x[1]["text"]
        with pytest.raises(ValueError):
            await s.configure(login="gone")
        assert (await m.providers.all_limits())["chatgpt:w"]["limits"][0]["used"] == 12
    run(m, go)


def test_a_provider_nobody_signed_in_to_is_refused(m):
    m.providers.known = {}
    s = m.get(m.create(m.work, provider="gemini")["id"])
    assert m.view(s.id)["provider"] == "claude"                         # a default that is not there any more
    with pytest.raises(ValueError):
        asyncio.run(s.configure(provider="gemini"))
    assert m.view(s.id)["provider"] == "claude"


def test_parallel_chats_of_another_provider_carry_the_conversation(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        await say(s, "the word is plum")
        p = m.get(m.parallel(s.id)["id"])
        assert m.view(p.id)["provider"] == "chatgpt"
        await say(p, "and?")
        assert "the word is plum" in sent(m)[-1] and sent(m)[-1].endswith("and?")
        await p.configure(provider="claude")
        await say(p, "you?")
        assert "the word is plum" in sent(m, "claude")[-1]
    run(m, go)


def test_a_chat_from_another_computer_without_a_transcript_brings_its_record(m):
    async def go():
        evs = [{"seq": 1, "ts": 1, "t": "user", "text": "the word is plum", "images": []}, {"seq": 2, "ts": 1, "t": "turned", "was": "claude", "provider": "chatgpt", "text": "x"}]
        s = m.get(m.receive("11111111-1111-1111-1111-111111111111", {"title": "T", "context": 5, "window": 9}, evs, m.work, None, "there")["id"])
        await say(s, "go on")
        assert "USER: the word is plum" in sent(m)[-1] and sent(m)[-1].endswith("go on")
        await say(s, "more")
        assert sent(m)[-1] == "more"
    run(m, go)


def test_a_device_may_visit_another_account(tmp_path):
    from server.phone import Auth
    db = Store(tmp_path / "t.db")
    a = Auth(db)
    token = a.redeem(a.code("Phone", account="main"), "full", "P")
    d = a.check(token)
    assert d["account"] == "main"
    a.visit(d["hash"], "two")
    assert a.check(token)["account"] == "two" and db.one("select account from devices")["account"] == "main"      # until a restart
    a.change(d["hash"], account="main")                                 # moved by hand, under Devices
    assert a.check(token)["account"] == "main"


def test_defaults_and_a_projects_exception(m, tmp_path, monkeypatch):
    m.db.set("provider", "chatgpt")
    assert m.view(m.create(m.work)["id"])["model"] == "gpt-big"
    monkeypatch.setattr(projects, "start", lambda cwd: {"provider": "gemini", "model": "gemini-flash"})
    r = m.view(m.create(m.work)["id"])
    assert (r["provider"], r["model"]) == ("gemini", "gemini-flash")
    assert m.view(m.create(m.work, model="haiku")["id"])["provider"] == "claude"


@pytest.mark.parametrize("only", [True, False])
def test_restricted_project_switches_to_chatgpt_without_file_access(m, monkeypatch, only):
    async def go():
        s = m.get(m.create(m.work)["id"])
        await say(s, "remember plum")
        monkeypatch.setattr(projects, "HOME", Path(m.work).parent)
        monkeypatch.setattr(projects, "is_project", lambda cwd: cwd == m.work)
        monkeypatch.setattr(projects, "view", lambda cwd: {"only": only, "folders": [] if only else [{"access": "read"}]})
        await s.configure(provider="chatgpt")
        assert "without access" in texts(s, "turned")[-1]
        await say(s, "what fruit?")
        assert "remember plum" in sent(m, "chatgpt")[-1]
        assert s.row["cwd"] == m.work
        assert s.proc.o["plain"] and s.proc.o["cwd"] == str(projects.PLAIN)
        assert not s.proc.o["folders"] and projects.PLAIN_RULES in s.proc.o["rules"]
        await s.configure(provider="claude")
        assert s.row["cwd"] == m.work
    run(m, go)


def test_a_project_with_folder_limits_blocks_gemini(m, monkeypatch):
    async def go():
        s = m.get(m.create(m.work, provider="gemini")["id"])
        monkeypatch.setattr(projects, "HOME", Path(m.work).parent)
        monkeypatch.setattr(projects, "is_project", lambda cwd: True)
        monkeypatch.setattr(projects, "view", lambda cwd: {"only": True, "folders": []})
        await s.send("hi")
        assert "limits which folders" in texts(s, "notice")[-1] and s.status == "idle"
    run(m, go)


def test_a_database_from_before_is_kept_as_it_was(tmp_path):
    f = tmp_path / "old.db"
    Store(f).run("insert into sessions(id,title,cwd,account,model,effort,mode,created,updated,started) values('a','T','c','main','opus','high','manual',1,1,1)")
    c = sqlite3.connect(f)
    for col in ("provider", "login", "lanes", "fallback"):
        c.execute(f"alter table sessions drop column {col}")
    c.commit(), c.close()
    r = Store(f).one("select * from sessions where id='a'")
    assert (r["provider"], r["lanes"], r["model"], r["title"]) == ("claude", "{}", "opus", "T")


def test_reading_commands_and_edits():
    assert command('"C:\\Program Files\\PowerShell\\7\\pwsh.exe" -Command \'echo \'\'a\'\'\'') == ("PowerShell", "echo 'a'")
    assert command("bash -lc 'ls -l'") == ("Bash", "ls -l") and command("ls") == ("Bash", "ls")
    assert edit("@@ -1,2 +1,2 @@\n a\n-b\n+c") == ("a\nb", "a\nc")
    c = codex.Codex({"model": "", "effort": "", "mode": "acceptEdits", "cwd": str(Path.cwd())})
    assert c.inside("x.txt") and not c.inside("../x.txt") and not c.inside(".git/hooks/pre-commit")


def test_the_tool_over_http_needs_its_key(anon, api):
    init = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert anon("POST", "/mcp/wrong/00000000-0000-0000-0000-000000000000", init).status == 404
    assert api("GET", "/api/boot").json["providers"]["claude"]["ready"]


def test_chatgpt_async_questions_during_and_after_a_turn(m):
    async def go():
        s = m.get(m.create(m.work, provider="chatgpt")["id"])
        # 1. Answered while the turn is still running: shown as AskUserQuestion card and steered into the running turn.
        await s.send("ASK_ASYNC WAIT_STEER")
        await until(lambda: s.perms, t=2)
        rid, p = next(iter(s.perms.items()))
        assert p["tool"] == "AskUserQuestion" and s.status == "waiting"
        assert [q["question"] for q in p["input"]["questions"]] == ["How to install?", "Count tokens?"]
        assert [o["label"] for o in p["input"]["questions"][0]["options"]] == ["One-click", "Manual"]
        assert not any("How to install?\n- One-click" in t for t in texts(s))
        s.answer(rid, True, updated={**p["input"], "answers": {"How to install?": "One-click", "Count tokens?": "Lifetime"}})
        await until(lambda: s.status == "idle")
        assert any("How to install?\n→ One-click\n\nCount tokens?\n→ Lifetime" in (x.get("steer") or "") for x in m.log())
        assert any("→ One-click" in e["text"] and e.get("ahead") for e in s.m.db.events(s.id, limit=99) if e["t"] == "user")

        # 2. Turn finishes before the user answers: the question card survives result() and starts a new turn when answered.
        n = len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"])
        await s.send("ASK_ASYNC")
        await until(lambda: len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) > n)
        assert s.perms and s.status == "waiting" and not s.turn
        rid, p = next(iter(s.perms.items()))
        s.answer(rid, True, updated={**p["input"], "answers": {"How to install?": "Manual", "Count tokens?": "Current chat"}})
        await until(lambda: s.status == "idle" and len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) > n + 1)
        assert "How to install?\n→ Manual\n\nCount tokens?\n→ Current chat" in sent(m, "chatgpt")[-1]

        # 3. Skipping mid-turn steers the skip notice; skipping after the turn ended simply dismisses the card.
        await s.send("ASK_ASYNC WAIT_STEER")
        await until(lambda: s.perms, t=2)
        rid, _ = next(iter(s.perms.items()))
        s.answer(rid, False, message="The user skipped the question. Use your judgment.")
        await until(lambda: s.status == "idle")
        assert any("skipped the question" in (x.get("steer") or "") for x in m.log())

        n = len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"])
        await s.send("ASK_ASYNC")
        await until(lambda: len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) > n)
        rid, _ = next(iter(s.perms.items()))
        s.answer(rid, False, message="The user skipped the question. Use your judgment.")
        assert not s.perms and s.status == "idle" and len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) == n + 1

        # 4. Writing a message directly or switching providers after the turn ended drops any unanswered async card.
        n = len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"])
        await s.send("ASK_ASYNC")
        await until(lambda: len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) > n)
        assert s.perms and s.status == "waiting"
        await say(s, "my own words")
        assert not s.perms and s.status == "idle"

        n = len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"])
        await s.send("ASK_ASYNC")
        await until(lambda: len([e for e in s.m.db.events(s.id, limit=99) if e["t"] == "result"]) > n)
        await s.configure(provider="claude")
        assert not s.perms and s.status == "idle" and s.row["provider"] == "claude"
    run(m, go)


@pytest.mark.parametrize("provider", ["local", "gemini"])
def test_text_choices(m, monkeypatch, provider):
    from server import local_models

    async def generate(model, messages):
        yield {"text": "Which one?\n- Red\n- Blue" if messages[-1]["content"] == "CHOICES" else "Thanks"}

    monkeypatch.setattr(local_models, "generate", generate)
    monkeypatch.setattr(local_models, "reason", lambda model: "")
    m.db.set("models", {"local": {"model": "local:first"}})

    async def go():
        s = m.get(m.create(m.work, provider=provider)["id"])
        await s.send("CHOICES")
        await until(lambda: s.perms)
        rid, card = next(iter(s.perms.items()))
        assert [o["label"] for o in card["input"]["questions"][0]["options"]] == ["Red", "Blue"]
        s.answer(rid, True, updated={"answers": {"Which one?": "Blue"}})
        await until(lambda: s.status == "idle" and len(texts(s)) == 2)
        assert any(e["text"] == "Which one?\n\u2192 Blue" for e in m.db.events(s.id, limit=20) if e["t"] == "user")
        assert not s.perms
    run(m, go)


def test_ordinary_text_does_not_prompt():
    for text in ("Steps:\n1. Open\n2. Close", "Ready?", "```\nExample?\n- A\n- B", "Why?\n- One"):
        assert not sessions.choice_question(text)
