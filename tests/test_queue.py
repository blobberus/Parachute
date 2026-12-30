"""Messages sent while Claude works wait for the turn to end, in order, and survive a restart."""
import asyncio
import json
import types

import pytest

from server.db import Store
from server.sessions import Manager

END = {"type": "result", "modelUsage": {}, "result": "ok"}


@pytest.fixture
def chat(tmp_path):
    db = Store(tmp_path / "q.db")
    hub = types.SimpleNamespace(send=lambda *a, **k: None)
    m = Manager(db, hub, "claude")
    m.told = []
    m.tell = lambda *a: m.told.append(a)
    s = m.get(m.create(str(tmp_path))["id"])
    s.wrote = []

    async def start():
        pass

    async def drain():
        pass
    s.start, s.proc = start, types.SimpleNamespace(stdin=types.SimpleNamespace(drain=drain), returncode=None)
    s.write = lambda o: s.wrote.append(o["message"]["content"])
    return s


def waiting(s):
    return [x["text"] for x in s.m.view(s.id)["queue"]]


async def rest():
    for _ in range(5):
        await asyncio.sleep(0)


def test_messages_wait_and_go_out_one_turn_each(chat):
    async def run():
        for t in ("one", "two", "/compact"):
            await chat.send(t)
        assert chat.wrote == ["one"] and waiting(chat) == ["two", "/compact"]
        chat.handle(END)
        assert chat.status == "working" and not chat.m.told          # no "done" between two messages
        await rest()
        assert chat.wrote == ["one", "two"] and waiting(chat) == ["/compact"]
        chat.handle(END)
        await rest()
        chat.handle(END)
        assert chat.wrote[-1] == "/compact" and chat.status == "idle" and len(chat.m.told) == 1
    asyncio.run(run())


def test_now_joins_the_turn(chat):
    async def run():
        await chat.send("one")
        await chat.send("two")
        await chat.send("three", now=True)
        assert chat.wrote == ["one", "three"] and waiting(chat) == ["two"]
        await chat.send("four")
        await chat.push(chat.m.queue[chat.id][1]["id"])
        assert chat.wrote[-1] == "four" and waiting(chat) == ["two"]
        await chat.push()
        assert chat.wrote[-1] == "two" and not waiting(chat)
    asyncio.run(run())


@pytest.mark.parametrize("why", ["stopped", "failed"])
def test_the_queue_rests_after_a_stop_or_an_error(chat, why):
    async def run():
        await chat.send("one")
        await chat.send("two")
        await chat.send("three")
        chat.halted = why == "stopped"
        chat.handle({**END, "is_error": why == "failed"})
        await rest()
        assert chat.status == "idle" and waiting(chat) == ["two", "three"]
        await chat.push()                                            # carries on, one at a time
        assert chat.wrote == ["one", "two"] and waiting(chat) == ["three"]
        chat.handle(END)
        await rest()
        assert chat.wrote[-1] == "three"
    asyncio.run(run())


def test_the_queue_survives_a_restart_and_can_be_emptied(chat):
    async def run():
        await chat.send("one")
        await chat.send("two", refs=[{"label": "a", "text": "b"}])
        again = Manager(chat.m.db, chat.m.hub, "claude")
        x = again.view(chat.id)["queue"][0]
        assert (x["text"], x["refs"], x["images"]) == ("two", 1, 0)
        assert again.unqueue(chat.id, x["id"])["refs"][0]["text"] == "b" and again.unqueue(chat.id, x["id"]) is None
        assert not Manager(chat.m.db, chat.m.hub, "claude").queue
        await chat.send("", images=[{"type": "text/plain", "data": ""}])   # refused at once, not when its turn comes
        assert waiting(chat) == ["two"]
    asyncio.run(run())


def test_a_message_sent_again_after_a_lost_link_counts_once(api):
    import os
    from aiohttp import ClientSession
    url = f"http://127.0.0.1:{os.environ['PARACHUTE_PORT']}"

    async def go():
        async with ClientSession(headers={"Cookie": api.cookie, "Origin": url}) as s, s.ws_connect(url + "/ws") as ws:
            for m in ({"do": "send", "sid": "nowhere", "cid": "one"},) * 2 + ({"do": "ping"},):     # a chat that is not there: taking it in shows as an error
                await ws.send_str(json.dumps(m))
            out = []
            while "pong" not in out:
                out.append(json.loads((await ws.receive(timeout=5)).data)["ch"])
            return [c for c in out if c in ("got", "error", "pong")]
    assert asyncio.run(go()) == ["got", "error", "got", "pong"]
