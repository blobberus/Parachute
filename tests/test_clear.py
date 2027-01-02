"""/clear empties a chat, /recover brings it back until the next message, and replies nobody saw are marked."""
import asyncio
import json
import types

import pytest

from server import images as pictures
from server.db import Store
from server.hub import Hub
from server.sessions import Manager

END = {"type": "result", "modelUsage": {}, "result": "ok"}


@pytest.fixture
def chat(tmp_path):
    db = Store(tmp_path / "c.db")
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path)}])
    m = Manager(db, Hub(), "claude")
    s = m.get(m.create(str(tmp_path))["id"])
    s.wrote = []

    async def nothing():
        pass
    s.start = s.stop = nothing
    s.proc = types.SimpleNamespace(stdin=types.SimpleNamespace(drain=nothing), returncode=None)
    s.write = lambda o: s.wrote.append(o["message"]["content"])
    return s


async def talk(s, text):
    await s.send(text)
    s.handle({"type": "system", "subtype": "init"})
    s.handle({"type": "assistant", "message": {"content": [{"type": "text", "text": "re: " + text}]}})
    s.handle(END)


def kinds(s):
    return [e["t"] for e in s.m.db.events(s.id)]


def aside(s):
    return len(s.m.db.events("cleared:" + s.id))


def test_clear_and_recover(chat, tmp_path):
    async def run():
        await talk(chat, "tides")
        chat.m.db.update(chat.id, context=5000, called=9, summary="sum", summary_for=9)
        chat.m.saw([chat.id])
        before, seqs = chat.row, [e["seq"] for e in chat.m.db.events(chat.id)]
        assert chat.argv(before)[-3:-1] == ["--resume", chat.id]
        await chat.clear()
        row = chat.m.view(chat.id)
        assert row["cleared"] is True and not row["context"] and "claude_id" not in row and row["title"] == "tides"
        assert kinds(chat) == ["cleared"] and chat.m.db.events(chat.id)[0]["seq"] == seqs[-1] + 1
        new = chat.argv(chat.row)[-2:]
        assert new[0] == "--session-id" and new[1] != chat.id
        await chat.clear()                                           # again, still empty: the conversation is not lost
        await chat.recover()
        after = chat.row
        assert after == before and [e["seq"] for e in chat.m.db.events(chat.id)][:-1] == seqs and kinds(chat)[-1] == "recovered"
        with pytest.raises(ValueError, match="nothing to bring back"):
            await chat.recover()
    asyncio.run(run())


def test_the_next_message_takes_its_place(chat, tmp_path):
    async def run():
        await talk(chat, "tides")
        await chat.clear()
        assert aside(chat)
        await talk(chat, "moons")
        assert not aside(chat) and kinds(chat) == ["cleared", "user", "text", "result"]
        row = chat.row
        assert row["title"] == "moons" and not row["cleared"]        # its name came from the first message, so it follows
        folder = tmp_path / "projects" / "x"
        folder.mkdir(parents=True)
        for name in (chat.id, row["claude_id"]):
            (folder / f"{name}.jsonl").write_text("{}")
        assert chat.m.transcript(row).stem == row["claude_id"]       # never the old one
        with pytest.raises(ValueError):
            await chat.recover()
        chat.m.db.update(chat.id, title="Mine")
        await chat.clear()
        await talk(chat, "stars")
        assert chat.row["title"] == "Mine"
    asyncio.run(run())


def test_what_was_cleared_is_deleted(chat, tmp_path, monkeypatch):
    binned = []
    monkeypatch.setattr("send2trash.send2trash", binned.append)

    async def run(**own):
        old = chat.row["claude_id"] or chat.id
        folder = tmp_path / "projects" / "x"
        (folder / old).mkdir(parents=True, exist_ok=True)
        (folder / f"{old}.jsonl").write_text("{}")
        pics = pictures.BASE / chat.id
        pics.mkdir(parents=True, exist_ok=True)
        one, both = "a" * 24 + ".png", "b" * 24 + ".png"
        for name in (one, both):
            (pics / name).write_text("x")
        await talk(chat, "tides")
        chat.record(t="done", id="1", pics=[one, both])
        if own:
            chat.m.db.update(chat.id, **own)
        await chat.clear()
        assert not binned and (pics / one).exists()                  # it can still come back
        chat.record(t="done", id="2", pics=[both])
        await talk(chat, "moons")
        await asyncio.get_running_loop().shutdown_default_executor()
        assert not (pics / one).exists() and (pics / both).exists()
        return {str(folder / f"{old}.jsonl"), str(folder / old)}
    assert asyncio.run(run()) == set(binned)
    binned.clear()
    path = tmp_path / "terminal.jsonl"
    path.write_text("{}")
    asyncio.run(run(resume_path=str(path)))                          # begun in a terminal: not ours to delete
    assert not binned


def test_not_while_it_works_or_messages_wait(chat):
    async def run():
        await chat.clear()                                           # an empty chat: nothing happens
        assert not chat.row["cleared"]
        await chat.send("one")
        with pytest.raises(ValueError, match="finish"):
            await chat.clear()
        await chat.send("two")
        with pytest.raises(ValueError, match="waiting"):
            await chat.clear()
        assert "user" in kinds(chat) and not aside(chat)
    asyncio.run(run())


def test_a_message_that_did_not_start_can_still_be_undone(chat):
    async def run():
        await talk(chat, "tides")
        await chat.clear()

        async def fail():
            raise ValueError("Folder not found")
        chat.start = fail
        await chat.send("moons")
        assert chat.row["cleared"] and aside(chat)
        await chat.recover()
        assert kinds(chat) == ["user", "text", "result", "recovered"]
    asyncio.run(run())


def test_a_failed_change_leaves_everything(chat):
    async def run():
        await talk(chat, "tides")
        before, was = chat.row, kinds(chat)
        update, chat.m.db.update = chat.m.db.update, lambda *a, **k: 1 / 0
        with pytest.raises(ZeroDivisionError):
            await chat.clear()
        chat.m.db.update = update
        assert chat.row == before and kinds(chat) == was and not aside(chat)
    asyncio.run(run())


def test_replies_nobody_saw(chat):
    async def run():
        m, c = chat.m, chat.m.hub.add("w")
        unseen = lambda: m.view(chat.id)["unseen"]
        await talk(chat, "one")
        assert unseen() == 1
        m.saw([chat.id], "other")                                    # a device of another account
        assert unseen() == 1
        m.saw([chat.id])
        assert unseen() == 0
        assert json.loads([c.q.get_nowait() for _ in range(c.q.qsize())][-1])["row"]["unseen"] == 0
        c.watch, c.focus = {chat.id}, True
        await talk(chat, "two")
        assert unseen() == 0
        c.focus = False                                              # on screen, with nobody there
        await talk(chat, "three")
        assert unseen() == 1
        m.db.update(chat.id, unseen=2)                               # marked by hand: being on screen or a new reply does not end it
        m.saw([chat.id])
        await talk(chat, "four")
        assert unseen() == 2
    asyncio.run(run())


def test_mark_as_unread(api, tmp_path):
    sid = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json["id"]
    assert api("PATCH", f"/api/sessions/{sid}", {"unread": True}).json["unseen"] == 2
    assert api("PATCH", f"/api/sessions/{sid}", {"title": "x"}).json["unseen"] == 2
    assert api("PATCH", f"/api/sessions/{sid}", {"unread": False}).json["unseen"] == 0


def test_over_http(api, tmp_path):
    sid = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json["id"]
    assert api("POST", f"/api/sessions/{sid}/clear", {}).json["cleared"] is False
    r = api("POST", f"/api/sessions/{sid}/recover", {})
    assert r.status == 400 and "nothing to bring back" in r.json["error"]
    assert api("DELETE", f"/api/sessions/{sid}").status == 200
