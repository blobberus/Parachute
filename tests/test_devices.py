"""Phones see every chat; other computers only look. Two servers here play two computers."""
import asyncio
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from aiohttp import ClientSession, web
from conftest import DATA, PORT, Client

from server import files, peers, phone
from server.db import Store
from server.hub import Hub
from server.sessions import Manager


@pytest.fixture
def viewer(anon, api, code):
    """A computer paired with this one, to look on."""
    r = anon("POST", "/api/peer/pair", {"code": code(role="view"), "name": "Laptop"})
    assert r.status == 200 and r.json["token"]
    c = Client()
    c.cookie = "parachute=" + r.json["token"]
    return c


@pytest.fixture
def chat(api, tmp_path):
    sid = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json["id"]
    yield sid
    api("DELETE", f"/api/sessions/{sid}")


def test_a_computer_that_looks_on_can_do_nothing_else(viewer, chat):
    for method, path in (("GET", "/"), ("GET", "/api/boot"), ("GET", "/api/tree?path=C:/"), ("GET", "/ws"), ("GET", "/js/main.js"),
                         ("GET", f"/api/sessions/{chat}/events"), ("GET", "/api/devices"), ("POST", "/api/devices"),
                         ("POST", "/api/sessions"), ("PATCH", f"/api/sessions/{chat}"), ("DELETE", f"/api/sessions/{chat}"),
                         ("PATCH", "/api/settings"), ("POST", "/api/terms"), ("POST", "/api/ask"), ("GET", "/api/peers/x/news")):
        assert viewer(method, path, {} if method != "GET" else None).status == 403, path
    d = viewer("GET", "/api/peer/news").json
    assert chat in [r["id"] for r in d["chats"]] and d["all"]
    assert not {"account", "resume_path", "mode"} & set(d["chats"][0])
    assert viewer("GET", f"/api/peer/chats/{chat}/events").status == 200
    for method in ("POST", "PATCH", "DELETE", "PUT"):
        assert viewer(method, f"/api/peer/chats/{chat}/events", {}).status == 405


@pytest.mark.parametrize("link, why", [
    ("http://pc.tail1.ts.net:8831/pair?code=" + "a" * 32, "phone"), ("pc.tail1.ts.net:8831", "only the computer's address"),
    ("hello", "not a Parachute link"), ("http://evil.example/connect#" + "a" * 32, "not a Parachute link"),
    ("http://me.tail1.ts.net:8831/connect#" + "a" * 32, "made on this computer")])
def test_a_wrong_link_says_what_is_wrong(link, why):
    db = SimpleNamespace(get=lambda k: ["me.tail1.ts.net:8831"] if k == "allowed_hosts" else "main", one=lambda *a: None)
    with pytest.raises(ValueError, match=why):
        asyncio.run(peers.Peers(db).connect(link))


def test_a_link_broken_over_lines_still_works():
    asked = []

    async def ask(url, *a, json, **k):
        asked.append((url, json["code"]))
        return "", b'{"name": "PC", "token": "t"}'
    p = peers.Peers(SimpleNamespace(get=lambda k: [] if k == "allowed_hosts" else "main", one=lambda *a: None, all=lambda *a: [], run=lambda *a: None))
    p.ask = ask
    asyncio.run(p.connect(" pc.Tail1.ts.net:8831/connect#" + "a" * 20 + "\n" + "b" * 12))
    assert asked == [("http://pc.tail1.ts.net:8831", "a" * 20 + "b" * 12)]


def test_an_https_link_falls_back_and_renews_the_entry_of_that_computer():
    row, asked, ran = {"id": "p1", "name": "PC", "url": "http://pc.tail1.ts.net:8831", "token": "old", "added": 0}, [], []

    async def ask(url, path, *a, **k):
        asked.append((url, path))
        if url.startswith("https"):
            raise peers.Unreachable("no")
        return "", b'{"name": "PC", "token": "new"}'
    p = peers.Peers(SimpleNamespace(get=lambda k: [] if k == "allowed_hosts" else "main", one=lambda *a: row, all=lambda *a: [row],
                                    run=lambda *a: ran.append(a[1:])))
    p.ask = ask
    assert asyncio.run(p.connect("https://pc.tail1.ts.net:8832/connect#" + "a" * 32)) == "p1"
    first = "http://pc.tail1.ts.net:8831"
    assert asked == [("https://pc.tail1.ts.net:8832", "/api/peer/pair"), (first, "/api/peer/pair"), (first, "/api/peer/leave")]
    assert ran == [("new", first, "p1")]


def test_full_control_is_the_choice_of_the_computer_looked_at(api, viewer, chat):
    assert viewer("GET", "/api/peer/role").json == {"control": False}
    assert api("PATCH", "/api/settings", {"peer_control": True}).status == 200
    try:
        assert viewer("GET", "/api/peer/role").json == {"control": True} and viewer("GET", "/api/peer/news").json["control"]
        assert viewer("GET", "/api/boot").status == 200
        assert viewer("PATCH", f"/api/sessions/{chat}", {"title": "From the laptop"}).status == 200
        for method, path in (("GET", "/api/devices"), ("POST", "/api/devices"), ("GET", "/api/peers"), ("GET", "/api/peers/x/to/api/boot"),
                             ("POST", "/api/push"), ("GET", "/"), ("GET", "/js/main.js")):
            assert viewer(method, path, {} if method == "POST" else None).status == 403, path      # it lets nobody else in
    finally:
        api("PATCH", "/api/settings", {"peer_control": False})
    assert viewer("GET", "/api/boot").status == 403


def test_working_through_here_on_another_computer(api, code, here, chat, tmp_path, monkeypatch):
    monkeypatch.setattr(peers, "HOST", re.compile(r"(http://127\.0\.0\.1:\d+)(?:/connect#([\w-]{20,60}))?"))
    (tmp_path / "a #1 & b.html").write_text("<p>over there</p>")

    async def go():
        app = web.Application()
        app["peers"], app["relays"] = here.peers, set()
        app.add_routes(peers.routes)
        run = web.AppRunner(app, shutdown_timeout=1)
        await run.setup()
        site = web.TCPSite(run, "127.0.0.1", 0)
        await site.start()
        base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        pid = await here.peers.connect(f"http://127.0.0.1:{PORT}/connect#{code(role='view')}")
        far = f"{base}/api/peers/{pid}/to"
        async with ClientSession() as s:
            async with s.get(far + "/api/boot") as r:
                assert r.status == 403
            async with s.get(f"{base}/api/peers/{pid}/role") as r:
                assert not (await r.json())["control"]
            api("PATCH", "/api/settings", {"peer_control": True})
            async with s.get(far + "/api/boot") as r:
                assert chat in [x["id"] for x in (await r.json())["sessions"]]
            async with s.patch(f"{far}/api/sessions/{chat}", json={"title": "Through here"}) as r:
                assert r.status == 200
            async with s.get(far + "/api/file", params={"path": str(tmp_path / "a #1 & b.html")}) as r:
                raw = (await r.json())["raw"]
            async with s.get(f"{base}/raw-of/{pid}{raw.removeprefix('/raw')}") as r:
                assert "over there" in await r.text() and "sandbox" in r.headers["Content-Security-Policy"]
            async with s.get(far + "/api/file", params={"path": str(tmp_path / "a #1 & b.html")}) as r:
                saved = (await r.json())["save"]
            async with s.get(f"{base}/raw-of/{pid}{saved.removeprefix('/raw')}") as r:
                assert r.headers["Content-Disposition"].startswith("attachment") and r.content_length == 17 == len(await r.read())
            async with s.get(f"{base}/raw-of/{pid}/x/y/z") as r:
                assert r.status >= 400
            for bad in ("/api/devices", "/api/peers", "/api/x/%2e%2e/devices"):
                async with s.get(far + bad) as r:
                    assert r.status in (403, 404, 500), bad             # 500: this small server has no `guard` to word it
            ws = await s.ws_connect(far + "/ws")
            await ws.send_json({"do": "watch", "sids": [chat], "focus": True})
            await asyncio.to_thread(api, "PATCH", f"/api/sessions/{chat}", {"title": "Seen live"})
            assert "Seen live" in (await ws.receive(timeout=5)).data
            await asyncio.to_thread(api, "PATCH", "/api/settings", {"peer_control": False})       # taken back: it ends at once
            while (m := await ws.receive(timeout=5)).type.name == "TEXT":
                pass
            assert m.type.name in ("CLOSE", "CLOSED", "CLOSING")
        await run.cleanup()
        await here.peers.close()
    try:
        asyncio.run(go())
    finally:
        api("PATCH", "/api/settings", {"peer_control": False})


def test_codes_are_for_one_kind_of_device(anon, code):
    view = code(role="view")
    assert anon("GET", "/pair?code=" + view).status == 401                  # a link for looking on opens no browser
    assert anon("POST", "/api/peer/pair", {"code": code()}).status == 403    # and the other way round
    assert anon("POST", "/api/peer/pair", {"code": view}).status == 200
    assert anon("POST", "/api/peer/pair", {"code": view}).status == 403


def test_a_chat_that_is_not_there_is_not_found(viewer):
    for what in ("events", "transcript", "files"):
        assert viewer("GET", f"/api/peer/chats/{uuid.uuid4()}/{what}").status == 404


def test_news_sends_only_what_changed(api, viewer, chat, tmp_path):
    other = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json["id"]
    ver = viewer("GET", "/api/peer/news").json["ver"]
    api("PATCH", f"/api/sessions/{chat}", {"title": "Renamed"})
    d = viewer("GET", f"/api/peer/news?ver={ver}").json
    assert not d["all"] and [(r["id"], r["title"]) for r in d["chats"]] == [(chat, "Renamed")]
    api("DELETE", f"/api/sessions/{other}")
    assert viewer("GET", f"/api/peer/news?ver={d['ver']}").json["gone"] == [other]


def test_unpairing_ends_it_and_leaving_too(api, viewer):
    assert viewer("POST", "/api/peer/leave", {}).status == 200
    assert viewer("GET", "/api/peer/news").status == 401


def test_only_tailnet_addresses(api):
    for link in ("http://127.0.0.1:8830/connect#" + "a" * 32, "https://evil.example/connect#" + "a" * 32,
                 "http://x.ts.net.evil.example/connect#" + "a" * 32, "http://x.ts.net@evil.example/connect#" + "a" * 32, "http://a.b.ts.net:8831"):
        assert api("POST", "/api/devices", {"op": "connect", "link": link}).status == 400, link
    assert peers.HOST.fullmatch("http://pc.tail1.ts.net:8831/connect#" + "a" * 32)


@pytest.fixture
def here(tmp_path):
    db = Store(tmp_path / "here.db")
    m = Manager(db, Hub(), "claude")
    return SimpleNamespace(db=db, mgr=m, peers=peers.Peers(db))


def test_look_and_copy(api, code, here, tmp_path, monkeypatch):
    """The whole way: connect by link, read, copy the history here, carry on from it."""
    monkeypatch.setattr(peers, "HOST", re.compile(r"(http://127\.0\.0\.1:\d+)(?:/connect#([\w-]{20,60}))?"))
    monkeypatch.setattr(peers, "FORKS", tmp_path / "forks")
    old = str(uuid.uuid4())
    folder = tmp_path / "work"
    folder.mkdir()
    # a finished conversation on the other computer, brought in from its Claude Code history
    sid = api("POST", "/api/sessions", {"cwd": str(folder)}).json["id"]
    log = tmp_path / f"{old}.jsonl"
    log.write_text('{"type":"user"}\n{"type":"assistant"}\n{"half', "utf-8")
    c = sqlite3.connect(DATA + "/parachute.db", timeout=10)
    c.execute("update sessions set title='Tides', started=1, resume_path=?, context=1234 where id=?", (str(log), sid))
    for n, e in enumerate(({"t": "user", "text": "hi", "images": ["a.png"]}, {"t": "tool", "id": "T", "name": "Bash", "input": {}}), 1):
        c.execute("insert into events values(?,?,1,?)", (sid, n, json.dumps(e)))
    c.commit()
    c.close()

    async def go():
        app = web.Application()
        app["peers"], app["mgr"] = here.peers, here.mgr
        pid = await here.peers.connect(f"http://127.0.0.1:{PORT}/connect#{code(role='view')}")
        for unpaired in (False, True):                        # connecting again gives a new key, even after being unpaired there
            old = here.peers.one(pid)["token"]
            if unpaired:
                await here.peers.ask(f"http://127.0.0.1:{PORT}", "/api/peer/leave", old, method="POST")
            assert await here.peers.connect(f"http://127.0.0.1:{PORT}/connect#{code(role='view')}") == pid
            assert len(here.peers.listing()) == 1 and here.peers.one(pid)["token"] != old
            with pytest.raises(RuntimeError, match="unpaired"):
                await here.peers.ask(f"http://127.0.0.1:{PORT}", "/api/peer/role", old)
        req = lambda **k: SimpleNamespace(app=app, match_info={"peer": pid, **k}, query={})
        got = json.loads((await peers.look(req(what="news"))).body)
        assert "Tides" in [r["title"] for r in got["chats"]]

        async def body():
            return {"sid": sid}
        r = req()
        r.json = body
        row = json.loads((await peers.copy(r)).body)["row"]
        folder.rename(tmp_path / "moved")                     # a folder this computer does not have
        assert json.loads((await peers.copy(r)).body) == {"folder": str(folder)}
        await here.peers.drop(pid)
        await here.peers.close()
        return row
    row = asyncio.run(go())
    assert row["id"] != sid and row["title"] == "Tides" and row["context"] == 1234 and not row["started"]
    full = here.db.one("select * from sessions where id=?", row["id"])
    assert Path(full["fork_from"]).read_text() == '{"type":"user"}\n{"type":"assistant"}\n'
    evs = here.db.events(row["id"])
    assert evs[0]["images"] == [] and [e["t"] for e in evs] == ["user", "tool", "done", "notice"]
    assert here.peers.listing() == []


def test_a_computer_connected_by_two_accounts_is_listed_once_and_keeps_the_key_that_works(anon, api, code, here):
    pair = lambda: anon("POST", "/api/peer/pair", {"code": code(role="view"), "name": "Twin"}).json["token"]
    good, dead = pair(), "gone" * 8
    url, add = f"http://127.0.0.1:{PORT}", lambda pid, token, at: here.db.run("insert into peers values(?,'PC',?,?,?,?)", pid, url, token, pid, at)
    add("aaaaaaaa", good, 1)
    add("bbbbbbbb", dead, 2)
    assert [p["id"] for p in here.peers.listing()] == ["bbbbbbbb"]

    async def go():
        app = web.Application()
        app["peers"], app["relays"] = here.peers, set()
        req = lambda pid: SimpleNamespace(app=app, match_info={"peer": pid, "what": "news"}, query={})
        both = await asyncio.gather(*(peers.their_role(req("bbbbbbbb")) for _ in range(2)))          # asked at the same time with the dead key
        assert ["why" in json.loads(r.body) for r in both] == [False, False]
        assert (await peers.look(req("bbbbbbbb"))).status == 200
        assert {p["token"] for p in here.db.all("select token from peers")} == {good}
        await here.peers.ask(url, "/api/peer/leave", good, method="POST")
        assert (await peers.look(req("bbbbbbbb"))).status == 410                                     # no other key is left
        assert json.loads((await peers.their_role(req("bbbbbbbb"))).body)["unpaired"]
        await here.peers.drop("bbbbbbbb")
        await here.peers.close()
    asyncio.run(go())
    assert here.db.all("select * from peers") == []


def test_every_device_sees_the_chats_of_all_accounts(tmp_path):
    db = Store(tmp_path / "t.db")
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path)}, {"id": "two", "name": "Two", "dir": str(tmp_path)}])
    hub = Hub()
    m = Manager(db, hub, "claude")
    a, b = m.create(tmp_path)["id"], m.create(tmp_path, "two")["id"]

    async def go():
        desk, phone = hub.add("desk"), hub.add("phone", "its-hash")
        read = lambda c: [json.loads(c.q.get_nowait()) for _ in range(c.q.qsize())]
        m.push_session(a), m.push_session(b)
        assert [x["row"]["id"] for x in read(desk)] == [x["row"]["id"] for x in read(phone)] == [a, b]
        hub.send(ch="live", sid=b, d="x")
        assert not read(desk) and not read(phone)                        # nobody has it on screen
        phone.watch = {b}
        hub.send(ch="live", sid=a, d="x"), hub.send(ch="live", sid=b, d="y")
        assert [x["d"] for x in read(phone)] == ["y"]
        await m.get(b).configure(account="main")                         # another plan answers: nobody loses the chat
        assert "gone" not in [x["ch"] for x in read(phone)]
    asyncio.run(go())


def test_waiting_for_news():
    async def go():
        hub = Hub()
        v = hub.ver
        assert hub.news(0) is None and hub.news(v + 9) is None and hub.news(v) == []
        w = asyncio.ensure_future(hub.wait(v, 5))
        await asyncio.sleep(0.01)
        hub.send(ch="live", sid="a1", d="word")
        await asyncio.sleep(0.01)
        assert not w.done()
        hub.send(ch="session", sid="a1")
        await asyncio.wait_for(w, 1)
        assert hub.news(v) == ["a1"]
        await asyncio.wait_for(hub.wait(hub.ver, 0.05), 1)
    asyncio.run(go())


def test_only_what_a_chat_made_can_be_downloaded(api, viewer, chat, tmp_path):
    """A computer that only looks on gets the files Claude made in that chat, each by a link that opens nothing else."""
    old = tmp_path / "old.txt"
    for name in ("report é.docx", "plan.md", "old.txt", "secret.key", ".env", "failed.txt", "huge.bin"):
        (tmp_path / name).write_bytes(b"12345678")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "out.csv").write_text("a,b")
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("no")
    os.utime(old, (1, 1))
    with open(tmp_path / "huge.bin", "r+b") as f:
        f.truncate(files.MAX_SAVE + 1)
    write = lambda n, i: {"t": "tool", "id": i, "name": "Write", "input": {"file_path": str(tmp_path / n)}}
    evs = [write("plan.md", "1"), write(".env", "2"), write("failed.txt", "3"), {"t": "done", "id": "3", "error": True}, write("huge.bin", "4"),
           {"t": "user", "text": "look at `secret.key`"},
           {"t": "text", "text": f"Saved `report é.docx` and [the table](sub/out.csv:3). I read `old.txt`, `.env`, `{outside}`, `../{outside.name}` and `\\\\pc\\share\\x.txt`."}]
    c = sqlite3.connect(DATA + "/parachute.db", timeout=10)
    c.executemany("insert into events values(?,?,1,?)", [(chat, n, json.dumps(e)) for n, e in enumerate(evs, 1)])
    c.commit()
    c.close()
    got = {f["name"]: f for f in viewer("GET", f"/api/peer/chats/{chat}/files").json}
    assert set(got) == {"report é.docx", "plan.md", "out.csv", "huge.bin"} and got["huge.bin"]["save"] == ""
    assert {f["name"] for f in api("GET", f"/api/sessions/{chat}/files").json} == set(got)
    one = lambda t: [f["name"] for f in viewer("GET", f"/api/peer/chats/{chat}/files?" + urlencode({"of": t})).json]
    assert one("sub/out.csv:3") == ["out.csv"] and one("secret.key") == [] and one(str(tmp_path / "plan.md")) == ["plan.md"]
    link = got["report é.docx"]["save"]
    r = viewer("GET", link, Range="bytes=2-4")
    assert r.status == 206 and r.text == "345" and r.headers["Content-Disposition"] == "attachment; filename*=UTF-8''report%20%C3%A9.docx"
    for other in ("plan.md", "secret.key", "old.txt", "sub/out.csv", "x/../secret.key"):
        assert viewer("GET", link.rsplit("/", 1)[0] + "/" + other).status in (400, 403, 404), other
    assert viewer("GET", f"/api/sessions/{chat}/files").status == 403
    assert api("GET", f"/api/file?path={tmp_path}/plan.md".replace("\\", "/")).json["save"] == got["plan.md"]["save"]


def test_https_is_added_beside_the_address_devices_already_use(monkeypatch):
    name, here, tcp, sites, certs = "pc.tail1.ts.net", f"http://127.0.0.1:{phone.PORT}", {}, {}, []

    def ts(*a, **k):
        if a[0] == "status":
            return json.dumps({"Self": {"DNSName": name + "."}, "CertDomains": certs or None})
        if a[1] == "status":
            return json.dumps({"TCP": tcp, "Web": sites})
        kind, port = next(x for x in a if x.startswith("--http"))[2:].split("=")
        if a[-1] == "off":
            assert tcp.pop(port) == {kind.upper(): True}
            del sites[f"{name}:{port}"]
        else:
            tcp[port], sites[f"{name}:{port}"] = {kind.upper(): True}, {"Handlers": {"/": {"Proxy": a[-1]}}}
        return ""
    monkeypatch.setattr(phone, "_ts", ts)
    st = phone.enable(True)
    assert st["url"] == st["plain"] == f"http://{name}:8831" and not st["https"] and st["hosts"] == [f"{name}:8831"]
    certs.append(name)
    st = phone.secure()
    assert st["url"] == f"https://{name}:8832" and st["https"] and st["hosts"] == [f"{name}:8831", f"{name}:8832"]
    assert st["plain"] == f"http://{name}:8831" and tcp["8831"] == {"HTTP": True}
    certs.clear()
    assert phone.link()["url"] == f"http://{name}:8831"                      # certificates turned off again
    assert not phone.enable(False)["on"] and not tcp
    certs.append(name)
    tcp["8832"], sites[f"{name}:8832"] = {"HTTPS": True}, {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9"}}}
    assert phone.enable(True)["url"] == f"http://{name}:8831"                # the port belongs to something else: left alone
    phone.enable(False)
    assert list(tcp) == ["8832"]
    tcp.clear()
    tcp["8831"], sites[f"{name}:8831"] = {"HTTPS": True}, {"Handlers": {"/": {"Proxy": here}}}
    assert phone.secure()["url"] == f"https://{name}:8831" and list(tcp) == ["8831"]     # set up by an older version
