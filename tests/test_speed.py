"""What keeps Parachute light: small downloads for phones, few extra processes, and a server that stops at once."""
import asyncio
import gzip
import re
import socket
import time
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import make_mocked_request

from server import app as A
from server.db import Store
from server.limits import Limits


def fetch(path, **headers):
    req = make_mocked_request("GET", path, headers={"Host": "desk.example.ts.net", "Accept-Encoding": "gzip", **headers},
                              match_info={"filename": path.split("/", 2)[2]})
    return A.zipped(req)


def test_a_phone_gets_scripts_compressed_and_only_once():
    r, plain = fetch("/js/chat.js"), (A.WEB / "js" / "chat.js").read_bytes()
    assert gzip.decompress(r.body) == plain and len(r.body) < len(plain) / 2
    assert "javascript" in r.content_type
    assert fetch("/js/chat.js", **{"If-None-Match": r.headers["ETag"]}).status == 304
    assert fetch("/js/../../server/app.py") is None and fetch("/js/none.js") is None


def test_every_module_is_loaded_ahead():
    page = (A.WEB / "index.html").read_text("utf-8")
    assert set(re.findall(r'modulepreload" href="/js/(\w+)\.js', page)) == {f.stem for f in (A.WEB / "js").glob("*.js")} - {"main", "graph"}      # graphs load when a reply has one


def test_a_running_chat_answers_for_the_limits():
    asked = []

    async def control(what, **k):
        asked.append(what)
        return {"rate_limits": {"limits": []}}
    chat = SimpleNamespace(proc=SimpleNamespace(returncode=None), ran_as="main", ran_on="claude", status="idle", stopping=False, control=control)
    mgr = SimpleNamespace(open={"x": chat}, account="main", db=SimpleNamespace(get=lambda k: [{"id": "main"}]))
    lim = Limits(mgr)
    asyncio.run(lim._one({"id": "main"}))
    assert asked == ["get_usage"] and lim.seen["main"]["limits"] == []
    now = [{"name": "5-hour", "used": 4, "resets": time.time() + 99}, {"name": "Weekly", "used": 9, "resets": time.time() - 9}]
    lim.seen["main"] = {"at": 0, "limits": now}
    asyncio.run(lim._one({"id": "main"}))
    assert lim.seen["main"]["limits"] == now[:1]                 # an empty answer leaves what still holds
    chat.proc.returncode = 0
    assert lim._chat("main") is None


def test_the_point_of_compaction_is_asked_once(monkeypatch):
    from server import limits
    asked = []

    async def ask(claude, d, *what, flags=()):
        asked.append(flags)
        return {"get_context_usage": {"isAutoCompactEnabled": True, "autoCompactThreshold": 967000}}
    monkeypatch.setattr(limits, "ask", ask)
    lim = Limits(SimpleNamespace(account="main", account_dir=lambda a: "", claude="", db=Store(":memory:")))      # the real one: it takes no account
    assert [asyncio.run(lim.compact_at()) for _ in range(2)] == [967000] * 2 and asked == [("--model", "claude-opus-5-5")]


def test_a_server_that_is_not_there_is_noticed_at_once(monkeypatch):
    desktop = pytest.importorskip("desktop")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(desktop, "PORT", port)
    monkeypatch.setattr(desktop, "URL", f"http://127.0.0.1:{port}")
    t = time.time()
    assert desktop.alive() is None and time.time() - t < .8                # Windows alone would try for a second


def test_an_ended_window_starts_from_nothing_and_a_slow_plan_holds_up_no_other(monkeypatch):
    from server import limits
    late, told, started = time.time() + 999, [], []
    old, fresh = [{"name": "5-hour", "used": 100, "resets": time.time() - 5}], [{"name": "5-hour", "used": 2, "resets": late}]
    monkeypatch.setattr(limits, "tidy", lambda r: r)

    async def control(what, **k):
        return old                                               # its program still has the answer from before the reset

    async def read(claude, d):
        started.append(d)
        return fresh, {}
    monkeypatch.setattr(limits, "read", read)

    async def go():
        hold = asyncio.Event()

        async def all_limits(fresh, tell):
            await hold.wait()
        chat = SimpleNamespace(proc=SimpleNamespace(returncode=None), ran_as="two", ran_on="claude", status="idle", stopping=False, control=control)
        mgr = SimpleNamespace(open={"x": chat}, account="two", claude="", db=SimpleNamespace(get=lambda k: [{"id": "two", "dir": "d"}]),
                              hub=SimpleNamespace(send=lambda **m: told.append(m)), providers=SimpleNamespace(all_limits=all_limits, known_limits=dict))
        lim = Limits(mgr)
        lim.seen["two"] = {"at": 0, "limits": old}
        now = lim.soon()                                         # at once, and true: the window is over
        assert now["two"]["limits"] == [{"name": "5-hour", "used": 0, "resets": None}] and not started
        for _ in range(5):
            await asyncio.sleep(0)
        assert started == ["d"] and [m["accounts"]["two"]["limits"] for m in told] == [fresh]      # told while the other provider is still asked
        assert lim.soon()["two"]["limits"] == fresh and len(started) == 1
        hold.set()
        await lim.reading
    asyncio.run(go())


def test_stopping_does_not_wait_for_an_open_page():
    async def go():
        app, hub = web.Application(), SimpleNamespace(clients={})

        async def live(req):
            ws = web.WebSocketResponse()
            await ws.prepare(req)
            hub.clients[ws] = 1
            async for _ in ws:
                pass
            return ws
        app.router.add_get("/ws", live)
        app["hub"] = hub
        app.on_shutdown.append(A.hang_up)
        run = web.AppRunner(app, shutdown_timeout=2)
        await run.setup()
        site = web.TCPSite(run, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        async with ClientSession() as s, s.ws_connect(f"http://127.0.0.1:{port}/ws"):
            t = time.time()
            await run.cleanup()                      # the page never answers: nothing reads from it here
            return time.time() - t
    assert asyncio.run(go()) < 8


def test_an_updated_copy_fetches_the_library_it_lacks(tmp_path, monkeypatch):
    from server import bootstrap as b
    asked = []

    def fetch(name, version, *rest):
        asked.append(name)
        if name == "katex":
            return "installed"
        raise OSError("offline") if name == "marked" else SystemExit("not the expected file")
    monkeypatch.setattr(b, "VENDOR", tmp_path)
    monkeypatch.setattr(b, "fetch", fetch)
    assert b.heal() == [] and not asked                             # never installed: install.ps1 does it
    (tmp_path / "marked.version").write_text("1")
    assert b.heal() == ["katex"] and len(asked) == len(b.PACKAGES)  # one that fails does not keep the others away


def test_a_page_can_tell_that_it_is_old(tmp_path, monkeypatch):
    import os
    for d in ("js", "css"):
        (tmp_path / d).mkdir()
    for f in ("index.html", "js/a.js", "css/a.css"):
        (tmp_path / f).write_text("x")
        os.utime(tmp_path / f, (1000, 1000))
    monkeypatch.setattr(A, "WEB", tmp_path)
    was = A.page_version()
    assert A.page_version() == was
    os.utime(tmp_path / "js/a.js", (2000, 2000))
    assert A.page_version() != was
