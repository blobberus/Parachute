"""Other computers that run Parachute. Each keeps its own chats; one may look at another's, never act on them.

The first half answers a computer that looks on (paired with the role "view", so `guard` lets it reach only
/api/peer/). The second half is this computer looking at others."""
import asyncio
import re
import shutil
import socket
import uuid
from pathlib import Path

import aiohttp
from aiohttp import web

from . import files, images
from .config import FORKS
from .db import WHO

routes = web.RouteTableDef()
ROW = ("id", "title", "cwd", "model", "effort", "created", "updated", "status", "agents", "context", "window",
       "totals", "pinned", "started")
HOLD = 25                                        # seconds a question for news stays open
HOST = re.compile(r"(https?://(?:[a-z0-9-]+\.)+ts\.net(?::\d+)?)(?:/connect#([\w-]{20,60}))?/?", re.I)     # only a tailnet
LINK = "On the other computer, open Settings, Devices, press “Let a computer look at this one” and paste the link it shows."
UUID = r"[0-9a-f-]{36}"


# ---- being looked at --------------------------------------------------------
def own(req, sid):
    """The chat, if it belongs to the account this device was paired with."""
    m = req.app["mgr"]
    if m.owner(sid) != WHO.get():
        raise KeyError(sid)
    return m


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
    m, hub, me = req.app["mgr"], req.app["hub"], WHO.get()
    ver, watch = int(req.query.get("ver") or 0), {}
    for part in filter(None, req.query.get("watch", "").split(",")[:12]):
        sid, _, seq = part.partition(":")
        watch[sid] = int(seq or 0)
    late = lambda: {s: e for s, n in watch.items() if m.listed(s, me) and (e := m.db.events_after(s, n))}
    if ver and not late():                       # a chat just opened there may already be behind
        await hub.wait(me, ver, HOLD)
    changed, now = hub.news(me, ver), hub.ver
    rows = m.views() if changed is None else [m.view(s) for s in changed if m.listed(s, me)]
    out = {"ver": now, "all": changed is None, "chats": [brief(r) for r in rows], "events": late(),
           "gone": [s for s in changed or () if not m.listed(s, me)]}
    return web.json_response(out)


@routes.get("/api/peer/chats/{id:" + UUID + "}/events")
async def events(req):
    sid = req.match_info["id"]
    m = own(req, sid)
    limit = 10 ** 6 if "all" in req.query else 400
    return web.json_response({"events": m.db.events(sid, int(req.query.get("before", 0)), limit), "row": brief(m.view(sid))})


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
        self.db, self.http = db, None

    def listing(self):
        me = self.db.get("account")
        return [{"id": p["id"], "name": p["name"], "url": p["url"], "added": p["added"]} for p in
                self.db.all("select * from peers where account=? order by name", me)]

    def one(self, pid):
        p = self.db.one("select * from peers where id=? and account=?", pid, self.db.get("account"))
        if not p:
            raise KeyError("that computer")
        return p

    async def ask(self, url, path, token="", timeout=20, method="GET", to=None, **kw):
        """Sends one request to another computer. `to` saves the answer in a file instead of returning it."""
        self.http = self.http or aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        kw["headers"] = {"Cookie": f"parachute={token}"} if token else {}
        try:
            async with self.http.request(method, url + path, allow_redirects=False,
                                         timeout=aiohttp.ClientTimeout(total=timeout, connect=6), **kw) as r:
                if r.status == 401:
                    raise RuntimeError("That computer has unpaired this one. Connect it again.")
                if r.status != 200:
                    try:
                        why = (await r.json()).get("error")
                    except (ValueError, aiohttp.ClientError):
                        why = ""
                    raise RuntimeError(why or f"That computer answered with an error ({r.status}).")
                if to:
                    with open(to, "wb") as f:
                        async for chunk in r.content.iter_chunked(1 << 18):
                            f.write(chunk)
                    return None
                return r.content_type, await r.read()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise RuntimeError("That computer cannot be reached. It may be asleep, or Parachute is closed there.") from e

    async def connect(self, link):
        link = re.sub(r"\s+", "", link).strip("<>\"'")                 # mail and chat apps break long links
        if "/pair?" in link:
            raise ValueError("That is the link for a phone or iPad. " + LINK)
        m = HOST.fullmatch(link if "://" in link else "http://" + link)
        if not m:
            raise ValueError("That is not a Parachute link. " + LINK)
        if not m[2]:
            raise ValueError("That is only the computer's address. " + LINK)
        url = m[1].lower()
        if url.split("://")[1] in self.db.get("allowed_hosts"):
            raise ValueError("That link was made on this computer, so it has to be pasted on the other one.")
        if self.db.one("select 1 x from peers where url=? and account=?", url, self.db.get("account")):
            raise ValueError("That computer is already connected.")
        import json
        _, body = await self.ask(url, "/api/peer/pair", method="POST", json={"code": m[2], "name": socket.gethostname()})
        got = json.loads(body)
        pid = uuid.uuid4().hex[:8]
        self.db.run("insert into peers values(?,?,?,?,?,strftime('%s','now'))", pid, str(got["name"])[:60], url,
                    got["token"], self.db.get("account"))
        return pid

    async def drop(self, pid):
        p = self.one(pid)
        try:                                     # so its list of devices does not keep a dead one
            await self.ask(p["url"], "/api/peer/leave", p["token"], 6, "POST")
        except RuntimeError:
            pass
        self.db.run("delete from peers where id=?", pid)

    async def close(self):
        if self.http:
            await self.http.close()


@routes.get("/api/peers")
async def listing(req):
    return web.json_response(req.app["peers"].listing())


@routes.get("/api/peers/{peer}/{what:news|chats/" + UUID + "/events|image/" + UUID + r"/[0-9a-f]{24}\.\w+}")
async def look(req):
    """Passes a read on. Only these three exist, so nothing here can change the other computer."""
    ps = req.app["peers"]
    p = ps.one(req.match_info["peer"])
    kind, body = await ps.ask(p["url"], "/api/peer/" + req.match_info["what"], p["token"], HOLD + 15, params=req.query)
    return web.Response(body=body, content_type=kind, headers={"Cache-Control": "private, max-age=31536000, immutable"}
                        if req.match_info["what"].startswith("image") else {"Cache-Control": "no-store"})


@routes.post("/api/peers/{peer}/copy")
async def copy(req):
    """Brings a chat's history here as a new chat of the account in use. The original is not touched."""
    import json
    ps, m, b = req.app["peers"], req.app["mgr"], await req.json()
    p, sid = ps.one(req.match_info["peer"]), str(uuid.UUID(b["sid"]))
    _, body = await ps.ask(p["url"], f"/api/peer/chats/{sid}/events", p["token"], 60, params={"all": "1"})
    d = json.loads(body)
    cwd = files.norm(b.get("cwd") or d["row"]["cwd"])
    if not cwd.is_dir():
        return web.json_response({"folder": d["row"]["cwd"]})          # not on this computer: the window asks for one
    new = str(uuid.uuid4())
    path = FORKS / new / f"{sid}.jsonl"
    path.parent.mkdir(parents=True)
    try:
        await ps.ask(p["url"], f"/api/peer/chats/{sid}/transcript", p["token"], 600, to=path)
        data = path.read_bytes()
        path.write_bytes(data[:data.rfind(b"\n") + 1])                 # drop a line still being written
        return web.json_response({"row": m.receive(new, d["row"], d["events"], cwd, path, p["name"])})
    except BaseException:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise
