"""Other computers that run Parachute. Each keeps its own chats; one may look at another's, and use it if it allows that.

The first half answers a computer that looks on (paired with the role "view", so `guard` lets it reach only
/api/peer/, and with the setting `peer_control` on also what `may` allows). The second half is this computer looking at
others: `look` for reading chats, `to` and `live` for full control, where the page works through here as if it were there."""
import asyncio
import re
import shutil
import socket
import uuid
from pathlib import Path

import aiohttp
from aiohttp import web
from yarl import URL

from . import files, images, made
from .config import FORKS, PLAIN
from .phone import SERVE_PORT

routes = web.RouteTableDef()
ROW = ("id", "title", "cwd", "model", "effort", "created", "updated", "status", "agents", "context", "window",
       "totals", "pinned", "started", "plain", "limit_until", "autocontinue")
HOLD = 25                                        # seconds a question for news stays open
HOST = re.compile(r"(https?://(?:[a-z0-9-]+\.)+ts\.net(?::\d+)?)(?:/connect#([\w-]{20,60}))?/?", re.I)     # only a tailnet
LINK = "On the other computer, open Settings, Devices, press “Let a computer look at this one” and paste the link it shows."
UUID = r"[0-9a-f-]{36}"


class Unreachable(RuntimeError):
    pass


class Unpaired(RuntimeError):
    def __init__(self):
        super().__init__("That computer has unpaired this one. Connect it again.")


# ---- being looked at --------------------------------------------------------
def own(req, sid):
    """The manager, if it has this chat."""
    m = req.app["mgr"]
    if not m.db.one("select 1 x from sessions where id=?", sid):
        raise KeyError(sid)
    return m


def may(path):
    """What full control covers: all but devices and further computers, so nobody is let in or reached through this one."""
    return path.startswith(("/api/", "/ws")) and not path.startswith(("/api/devices", "/api/peers", "/api/push", "/api/me"))


@routes.get("/api/peer/role")
async def role(req):
    return web.json_response({"control": bool(req.app["db"].get("peer_control"))})


def brief(row):
    return {k: row[k] for k in ROW}


@routes.post("/api/peer/pair")
async def pair(req):
    b = await req.json()
    token = req.app["auth"].redeem(str(b.get("code", "")), "view", str(b.get("name", "")).strip())
    if not token:
        raise PermissionError("That link has expired or was used. Make a new one on the other computer.")
    return web.json_response({"token": token, "name": socket.gethostname()})


@routes.post("/api/peer/leave")
async def leave(req):
    req.app["auth"].revoke(req["device"]["hash"])
    return web.json_response({})


@routes.get("/api/peer/news")
async def news(req):
    """Held open until a chat changes, so a computer that looks on asks about twice a minute when nothing does."""
    m, hub = req.app["mgr"], req.app["hub"]
    ver, watch = int(req.query.get("ver") or 0), {}
    for part in filter(None, req.query.get("watch", "").split(",")[:12]):
        sid, _, seq = part.partition(":")
        watch[sid] = int(seq or 0)
    late = lambda: {s: e for s, n in watch.items() if m.listed(s) and (e := m.db.events_after(s, n))}
    if ver and not late():                       # a chat just opened there may already be behind
        await hub.wait(ver, HOLD)
    changed, now = hub.news(ver), hub.ver
    rows = [r for r in m.views() if not r["run"]] if changed is None else [m.view(s) for s in changed if m.listed(s)]
    out = {"ver": now, "control": bool(m.db.get("peer_control")), "all": changed is None, "chats": [brief(r) for r in rows], "events": late(),
           "gone": [s for s in changed or () if not m.listed(s)]}
    return web.json_response(out)


@routes.get("/api/peer/chats/{id:" + UUID + "}/events")
async def events(req):
    sid = req.match_info["id"]
    m = own(req, sid)
    limit = 10 ** 6 if "all" in req.query else 400
    return web.json_response({"events": m.db.events(sid, int(req.query.get("before", 0)), limit), "row": brief(m.view(sid))})


@routes.get("/api/peer/chats/{id:" + UUID + "}/files")
async def made_there(req):
    """What this chat made, each with a link to that one file. The link goes through /raw-of/ on the computer looking on."""
    m = own(req, req.match_info["id"])
    return web.json_response(await asyncio.to_thread(made.of, m.db, req.match_info["id"], req.query.get("of", "")))


@routes.get("/api/peer/chats/{id:" + UUID + "}/transcript")
async def transcript(req):
    sid = req.match_info["id"]
    m = own(req, sid)
    row = m.db.one("select * from sessions where id=?", sid)
    path = m.transcript(row) if row["started"] else Path(row["fork_from"]) if row["fork_from"] else None
    if not path or not path.is_file():
        raise ValueError("Claude Code there no longer has this conversation, so it cannot be copied.")
    return web.FileResponse(path, headers={"Content-Type": "application/x-ndjson"})


@routes.get("/api/peer/image/{id:" + UUID + "}/{name}")
async def image(req):
    own(req, req.match_info["id"])
    return web.FileResponse(images.path(req.match_info["id"], req.match_info["name"]),
                            headers={"Cache-Control": "private, max-age=31536000, immutable"})


# ---- looking at others ------------------------------------------------------
class Peers:
    def __init__(self, db):
        self.db, self.http, self.instead = db, None, {}

    def listing(self):
        """Each computer once. It may have several entries, from when every account connected it for itself."""
        once = {URL(p["url"]).host: p for p in self.db.all("select * from peers order by added")}
        return [{"id": p["id"], "name": p["name"], "url": p["url"], "added": p["added"]} for p in
                sorted(once.values(), key=lambda p: p["name"])]

    def same(self, host):
        """All entries of one computer."""
        return [p for p in self.db.all("select * from peers") if URL(p["url"]).host == host]

    def spare(self, token):
        """The key of another entry of the same computer, once it refuses this one. Its entries then share that key."""
        if token in self.instead:                # asked with the old key while another request found this out
            return self.instead[token]
        p = self.db.one("select * from peers where token=?", token)
        new = p and next((x["token"] for x in self.same(URL(p["url"]).host) if x["token"] != token), None)
        if new:
            self.instead[token] = new
            self.db.run("update peers set token=? where token=?", new, token)
        return new

    def one(self, pid):
        p = self.db.one("select * from peers where id=?", pid)
        if not p:
            raise KeyError("that computer")
        return p

    def session(self):
        self.http = self.http or aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        return self.http

    async def ask(self, url, path, token="", timeout=20, method="GET", to=None, **kw):
        """Sends one request to another computer. `to` saves the answer in a file instead of returning it."""
        self.session()
        kw["headers"] = {"Cookie": f"parachute={token}"} if token else {}
        try:
            async with self.http.request(method, url + path, allow_redirects=False,
                                         timeout=aiohttp.ClientTimeout(total=timeout, connect=6), **kw) as r:
                if r.status == 401:
                    raise Unpaired
                if r.status != 200:
                    try:
                        why = (await r.json()).get("error")
                    except (ValueError, aiohttp.ClientError):
                        why = "That computer has an older version of Parachute. Update it there." if r.status == 404 else ""
                    raise RuntimeError(why or f"That computer answered with an error ({r.status}).")
                if to:
                    with open(to, "wb") as f:
                        async for chunk in r.content.iter_chunked(1 << 18):
                            f.write(chunk)
                    return None
                return r.content_type, await r.read()
        except Unpaired:
            if not (new := token and self.spare(token)):
                raise
            return await self.ask(url, path, new, timeout, method, to, **kw)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise Unreachable("That computer cannot be reached. It may be asleep, or Parachute is closed there.") from e

    async def connect(self, link):
        link = re.sub(r"\s+", "", link).strip("<>\"'")                 # mail and chat apps break long links
        if "/pair?" in link:
            raise ValueError("That is the link for a phone or iPad. " + LINK)
        m = HOST.fullmatch(link if "://" in link else "http://" + link)
        if not m:
            raise ValueError("That is not a Parachute link. " + LINK)
        if not m[2]:
            raise ValueError("That is only the computer's address, without the one-time code that lets this one in. " + LINK)
        url = m[1].lower()
        if url.split("://")[1] in self.db.get("allowed_hosts"):
            raise ValueError("That link was made on this computer, so it has to be pasted on the other one.")
        was = next((p for p in self.listing() if URL(p["url"]).host == URL(url).host), None)
        import json
        pair = {"method": "POST", "json": {"code": m[2], "name": socket.gethostname()}}
        try:
            _, body = await self.ask(url, "/api/peer/pair", **pair)
        except Unreachable:                      # its certificate may not be ready or trusted here; the first address needs none
            plain = f"http://{URL(url).host}:{SERVE_PORT}"
            if url == plain or not url.startswith("https"):
                raise
            _, body = await self.ask(url := plain, "/api/peer/pair", **pair)
        got = json.loads(body)
        if was:                                  # connected again, as it may have unpaired this one: same entry, new key
            olds = self.same(URL(url).host)
            for p in olds:
                self.db.run("update peers set token=?, url=? where id=?", got["token"], url, p["id"])
            await self.leave(url, olds)
            return was["id"]
        pid = uuid.uuid4().hex[:8]
        self.db.run("insert into peers values(?,?,?,?,?,strftime('%s','now'))", pid, str(got["name"])[:60], url,
                    got["token"], self.db.get("account"))
        return pid

    async def leave(self, url, entries):
        """Gives keys back, so its list of devices does not keep dead ones."""
        for token in {p["token"] for p in entries}:
            try:
                await self.ask(url, "/api/peer/leave", token, 6, "POST")
            except RuntimeError:
                pass

    async def drop(self, pid):
        p = self.one(pid)
        olds = self.same(URL(p["url"]).host)
        for x in olds:
            self.db.run("delete from peers where id=?", x["id"])
        await self.leave(p["url"], olds)

    async def close(self):
        if self.http:
            await self.http.close()


@routes.get("/api/peers")
async def listing(req):
    return web.json_response(req.app["peers"].listing())


@routes.get("/api/peers/{peer}/{what:news|chats/" + UUID + "/(?:events|files)|image/" + UUID + r"/[0-9a-f]{24}\.\w+}")
async def look(req):
    """Passes a read on. Only these exist, so nothing here can change the other computer."""
    ps = req.app["peers"]
    p = ps.one(req.match_info["peer"])
    try:
        kind, body = await ps.ask(p["url"], "/api/peer/" + req.match_info["what"], p["token"], HOLD + 15, params=req.query)
    except Unpaired as e:
        return web.json_response({"error": str(e)}, status=410)
    return web.Response(body=body, content_type=kind, headers={"Cache-Control": "private, max-age=31536000, immutable"}
                        if req.match_info["what"].startswith("image") else {"Cache-Control": "no-store"})


@routes.get("/api/peers/{peer}/role")
async def their_role(req):
    """Whether that computer allows full control now. One from before there was a choice only shows its chats."""
    import json
    ps = req.app["peers"]
    p = ps.one(req.match_info["peer"])
    try:
        return web.json_response(json.loads((await ps.ask(p["url"], "/api/peer/role", p["token"], 8))[1]))
    except RuntimeError as e:
        return web.json_response({"control": False, "why": str(e), "unpaired": isinstance(e, Unpaired)})


KEEP = ("Content-Type", "Content-Disposition", "Content-Range", "Accept-Ranges", "Cache-Control", "Content-Security-Policy",
        "X-Content-Type-Options", "Referrer-Policy", "Access-Control-Allow-Origin", "ETag", "Last-Modified")


async def relay(req, p, start, token):
    """Passes one request on and its answer back as it arrives, so a reply being written is seen being written."""
    url = URL(p["url"] + start + req.rel_url.raw_path.split("/", 4 if token else 3)[-1].removeprefix("to/"), encoded=True)
    send = {k: v for k in ("Content-Type", "Range", "If-None-Match", "If-Modified-Since") if (v := req.headers.get(k))}
    if token:
        send["Cookie"] = f"parachute={token}"
    try:
        async with req.app["peers"].session().request(
                req.method, url.with_query(req.rel_url.query), data=req.content if req.path.endswith("/api/upload") else await req.read() or None, headers=send, allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=None, connect=6)) as r:
            if r.status == 401 and token:
                if (new := req.app["peers"].spare(token)) and not req.path.endswith("/api/upload"):
                    return await relay(req, p, start, new)
                return web.json_response({"error": str(Unpaired())}, status=410)       # 401 would tell the page that it is signed out here
            out = web.StreamResponse(status=r.status, headers={k: r.headers[k] for k in KEEP if k in r.headers})
            if r.status in (200, 206) and r.content_length is not None and "Content-Encoding" not in r.headers:
                out.content_length = r.content_length        # shows how far a download is, and that a broken one is broken
            await out.prepare(req)
            async for chunk in r.content.iter_any():
                await out.write(chunk)
            await out.write_eof()
            return out
    except (aiohttp.ClientConnectionError, asyncio.TimeoutError) as e:
        raise RuntimeError("That computer cannot be reached. It may be asleep, or Parachute is closed there.") from e


@routes.route("*", "/api/peers/{peer}/to/{path:api/.+}")
async def to(req):
    p, path = req.app["peers"].one(req.match_info["peer"]), "/" + req.match_info["path"]
    if not may(path):
        raise PermissionError("That is managed on the other computer.")
    return await relay(req, p, "/", p["token"])


@routes.get("/raw-of/{peer}/{path:.+}")
async def raw_of(req):
    """A preview of a file over there. Like /raw/ it carries no cookie: the signature in the path is checked there."""
    p = req.app["peers"].db.one("select url from peers where id=?", req.match_info["peer"])
    if not p:
        raise web.HTTPNotFound()
    return await relay(req, p, "/raw/", "")


@routes.get("/api/peers/{peer}/to/{path:ws(?:/term/[\\w-]+)?}")
async def live(req):
    """The live connection to that computer. When either end closes, so does the other."""
    ps = req.app["peers"]
    p = ps.one(req.match_info["peer"])
    try:
        there = await ps.session().ws_connect(p["url"] + "/" + req.match_info["path"], headers={"Cookie": f"parachute={p['token']}"},
                                              heartbeat=25, max_msg_size=40_000_000, timeout=aiohttp.ClientWSTimeout(ws_close=2))
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise RuntimeError("That computer cannot be reached, or allows only looking.") from e
    here = web.WebSocketResponse(heartbeat=25, max_msg_size=40_000_000, timeout=2)
    await here.prepare(req)
    req.app["relays"].add(here)

    async def pump(a, b):
        async for m in a:
            if m.type != aiohttp.WSMsgType.TEXT:
                break
            await b.send_str(m.data)
    ends = [asyncio.ensure_future(pump(here, there)), asyncio.ensure_future(pump(there, here))]
    try:
        await asyncio.wait(ends, return_when=asyncio.FIRST_COMPLETED)
    finally:
        req.app["relays"].discard(here)
        for t in ends:
            t.cancel()
        await asyncio.gather(*ends, there.close(), here.close(), return_exceptions=True)
    return here


def folder(row, chosen=""):
    """Where a copied chat goes on. One without a folder has none here either, whatever its place is called over there."""
    return PLAIN if row.get("plain") and not chosen else files.norm(chosen or row["cwd"])


@routes.post("/api/peers/{peer}/copy")
async def copy(req):
    """Brings a chat's history here as a new chat of the account in use. The original is not touched."""
    import json
    ps, m, b = req.app["peers"], req.app["mgr"], await req.json()
    p, sid = ps.one(req.match_info["peer"]), str(uuid.UUID(b["sid"]))
    _, body = await ps.ask(p["url"], f"/api/peer/chats/{sid}/events", p["token"], 60, params={"all": "1"})
    d = json.loads(body)
    cwd = folder(d["row"], b.get("cwd"))
    if not cwd.is_dir():
        return web.json_response({"folder": d["row"]["cwd"]})          # not on this computer: the window asks for one
    new = str(uuid.uuid4())
    path = FORKS / new / f"{sid}.jsonl"
    path.parent.mkdir(parents=True)
    try:
        if any(e["t"] == "turned" for e in d["events"]):               # held with several providers: no transcript has all of it, the record has
            return web.json_response({"row": m.receive(new, d["row"], d["events"], cwd, None, p["name"])})
        try:
            await ps.ask(p["url"], f"/api/peer/chats/{sid}/transcript", p["token"], 600, to=path)
        except RuntimeError as e:
            if "no longer has this conversation" not in str(e):
                raise
            return web.json_response({"row": m.receive(new, d["row"], d["events"], cwd, None, p["name"])})
        data = path.read_bytes()
        path.write_bytes(data[:data.rfind(b"\n") + 1])                 # drop a line still being written
        return web.json_response({"row": m.receive(new, d["row"], d["events"], cwd, path, p["name"])})
    except BaseException:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise
