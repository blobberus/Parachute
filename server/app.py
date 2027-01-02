"""HTTP and WebSocket API. Start with:  python -m server.app"""
import asyncio
import gzip
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from collections import deque
from pathlib import Path
from urllib.parse import quote, urlsplit

from aiohttp import WSMsgType, web

from . import agents, ask, bootstrap, files, gitops, history, images, limits, local_models, local_setup, made, notify, office, peers, phone, projects, providers, rates, reach, recall, skills, slides, update, voice, window
from .config import (ACCOUNTS, DATA, DEFAULTS, NO_WINDOW, PLAIN, UPLOADS, PORT, ROOT, THEMES, USER_THEMES, VENDOR, WEB)
from .db import WHO, Store
from .hub import Hub
from .phone import WINDOW
from .sessions import MODES, Manager, transcripts
from .terminal import Terminals

COOKIE = "parachute"
OPEN_PATHS = {"/pair", "/connect", "/api/peer/pair", "/manifest.webmanifest", "/icon.svg", "/icon-180.png", "/icon-512.png", "/api/health",
              "/api/launch"}
routes = web.RouteTableDef()
json_out = lambda d, **k: web.json_response(d, dumps=lambda o: json.dumps(o, ensure_ascii=False), **k)
off = asyncio.to_thread          # blocking work leaves the event loop free


# ---- security ---------------------------------------------------------------
@web.middleware
async def guard(req, handler):
    app = req.app
    allowed = {f"127.0.0.1:{PORT}", f"localhost:{PORT}", *app["db"].get("allowed_hosts")}
    if req.host not in allowed:                                  # DNS rebinding
        return web.Response(status=421, text="Unknown host")
    raw = req.path.startswith(("/raw/", "/raw-of/"))
    if not raw and req.path not in OPEN_PATHS and not req.path.startswith(("/mcp/", "/photo/")):
        req["device"] = d = app["auth"].check(req.cookies.get(COOKIE))
        if not d:
            if req.path == "/":
                return web.FileResponse(WEB / "locked.html", status=401)
            return web.Response(status=401, text="Not signed in")
        looks, own = d["role"] == "view", req.path.startswith("/api/peer/")
        if looks and not own and not (app["db"].get("peer_control") and peers.may(req.path)) or own and not looks:
            return json_out({"error": "This device can only look at chats."}, status=403)     # what other computers get
        WHO.set(d["account"])
        if d["account"] and req.path.startswith("/api/sessions/") and req.match_info.get("id", "new") != "new":
            mine(app, req.match_info["id"])
    origin = req.headers.get("Origin")
    if origin and (req.method not in ("GET", "HEAD") or req.headers.get("Upgrade")):
        if urlsplit(origin).netloc != req.host:                  # another site driving this one
            return web.Response(status=403, text="Wrong origin")
    try:
        res = await handler(req)
    except web.HTTPException:
        raise
    except (KeyError, FileNotFoundError) as e:
        return json_out({"error": f"Not found: {e.args[-1] if e.args else ''}"}, status=404)
    except FileExistsError as e:
        return json_out({"error": str(e), "conflict": True}, status=409)
    except PermissionError as e:
        return json_out({"error": str(e) or "Not allowed"}, status=403)
    except (ValueError, RuntimeError, OSError, asyncio.TimeoutError, subprocess.TimeoutExpired) as e:
        return json_out({"error": str(e) or "Timed out"}, status=400)
    if not res.prepared:
        res.headers.setdefault("X-Content-Type-Options", "nosniff")
        res.headers.setdefault("Referrer-Policy", "no-referrer")
    return res


def mine(app, sid):
    """A device sees the chats of its own account. This keeps accounts apart; it is not a wall around a full device,
    which can open a terminal."""
    if WHO.get() and app["mgr"].owner(sid) != WHO.get():
        raise web.HTTPNotFound(text="Not found")


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; "
       "font-src 'self' data:; media-src 'self' blob:; frame-src 'self'; worker-src 'self' blob:; "
       "connect-src 'self' ws: wss:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


@routes.get("/")
async def index(req):
    return web.FileResponse(WEB / "index.html", headers={"Content-Security-Policy": CSP, "Cache-Control": "no-cache"})


@routes.get("/pair")
async def pair(req):
    code = req.query.get("code", "")
    named = req.app["auth"].codes.get(code, (0, ""))[1]
    token = req.app["auth"].redeem(code, called=phone.kind(req.headers.get("User-Agent", "")) if named == "Phone" else "")
    if not token:
        return web.FileResponse(WEB / "locked.html", status=401)
    # A Strict cookie set on a redirect from a QR scan is not sent on that redirect, so land via a page.
    page = web.Response(content_type="text/html", text='<!doctype html><meta http-equiv="refresh" content="0;url=/">')
    page.set_cookie(COOKIE, token, max_age=400 * 86400, httponly=True, samesite="Strict", path="/")
    return page


@routes.get("/connect")
async def connect_page(req):
    return web.Response(text="This link is for another computer. Paste it in Parachute there: Settings, Devices, Connect a computer.")


@routes.get("/api/health")
async def health(req):
    m = req.app["mgr"]
    return json_out({"parachute": True, "stale": stale(), "busy": any(s.status != "idle" for s in m.open.values())})


@routes.post("/api/launch")
async def launch(req):
    """The desktop shell proves it can read launch.key and gets a single-use code."""
    import hmac
    b = await req.json()
    if not hmac.compare_digest(str(b.get("key", "")), req.app["auth"].key):
        raise PermissionError("Bad key")
    if b.get("stop"):
        asyncio.get_running_loop().call_later(0.2, req.app["stop"].set)
        return json_out({})
    if b.get("role") == "view":
        return json_out({"code": req.app["auth"].code("Computer", 60, "view", b.get("account") or "main")})
    return json_out({"code": req.app["auth"].code(WINDOW if b.get("window") else "This computer", 60),
                     "keep": req.app["db"].get("keep_running")})


# ---- boot and settings ------------------------------------------------------
def themes():
    out = {}
    for base, mine in ((THEMES, False), (USER_THEMES, True)):
        for f in sorted(base.glob("*.conf")):
            out[f.stem] = {"id": f.stem, "text": f.read_text("utf-8", "replace"), "mine": mine}
    return list(out.values())


STARTED = time.time()


def stale():
    """The code was updated while this server ran: the page is new already, the server is not."""
    return any(f.stat().st_mtime > STARTED for f in Path(__file__).parent.glob("*.py"))


def page_version():
    """Changes with any file of the page, so that one left open or asleep through an update can tell."""
    return max(f.stat().st_mtime_ns for d in ("js", "css", ".") for f in (WEB / d).iterdir() if f.is_file()) // 1000000


@routes.post("/api/restart")
async def restart(req):
    """Starts the server again with the code as it is now. Pages reconnect by themselves."""
    req.app["again"] = True
    asyncio.get_running_loop().call_later(0.2, req.app["stop"].set)
    return json_out({})


@routes.get("/api/update")
async def update_check(req):
    return json_out(await update.check())


@routes.post("/api/update")
async def update_install(req):
    return json_out(await update.install(str((await req.json())["to"])))


@routes.get("/api/boot")
async def boot(req):
    a = req.app
    m = a["mgr"]
    return json_out({"settings": a["db"].settings(), "sessions": m.views(), "themes": themes(),
                     "projects": await off(projects.listing), "catalog": m.catalog, "terms": a["terms"].view(),
                     "peers": a["peers"].listing(), "home": str(Path.home()), "plain": str(PLAIN), "vscode": bool(vscode()), "modes": MODES,
                     "providers": m.providers.view(),
                     "visit": [{"id": x["id"], "name": x["name"]} for x in a["db"].get("accounts")] if WHO.get() and may_visit(req) else [], "stale": stale(), "page": page_version()})


@routes.patch("/api/settings")
async def set_settings(req):
    b = await req.json()
    editable = set(DEFAULTS) - {"account", "accounts", "allowed_hosts", "logins"}
    if bad := set(b) - editable:
        raise ValueError(f"Not a setting: {', '.join(bad)}")
    for k, v in b.items():
        if not isinstance(v, type(DEFAULTS[k])) and not (isinstance(v, (int, float)) and isinstance(DEFAULTS[k], int)):
            raise ValueError(f"Wrong type for {k}")
        if k == "reach" and v not in reach.MODES:
            raise ValueError("Web reach is off, ask or auto")
        req.app["db"].set(k, v)
    if b.get("peer_control") is False:                         # computers that were using this one stop at once
        for d in req.app["db"].all("select hash from devices where role='view'"):
            req.app["hub"].kick(d["hash"])
    req.app["mgr"].tell_settings()
    return json_out(req.app["db"].settings())


@routes.put("/api/themes/{id}")
async def save_theme(req):
    tid = re.sub(r"[^a-z0-9-]+", "-", req.match_info["id"].lower()).strip("-")
    text = (await req.json())["text"]
    if not tid or len(text) > 50_000:
        raise ValueError("Give the theme a name.")
    (USER_THEMES / f"{tid}.conf").write_text(text, "utf-8")
    req.app["hub"].send(ch="themes", themes=themes())
    return json_out({"id": tid})


@routes.delete("/api/themes/{id}")
async def drop_theme(req):
    f = USER_THEMES / f"{Path(req.match_info['id']).name}.conf"
    f.unlink(missing_ok=True)
    req.app["hub"].send(ch="themes", themes=themes())
    return json_out({})


def find_claude():
    """Also looks where its installers put it, for when Windows has not passed on the new PATH yet."""
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    return shutil.which("claude") or next((str(p) for p in (Path.home() / ".local/bin/claude.exe",
                                                            local / "Microsoft/WinGet/Links/claude.exe") if p.is_file()), None)


# ---- accounts ---------------------------------------------------------------
async def auth_status(mgr, a):
    from .config import child_env
    p = await asyncio.create_subprocess_exec(mgr.claude, "auth", "status", env=child_env(a["dir"]),
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                             creationflags=NO_WINDOW)
    out, _ = await asyncio.wait_for(p.communicate(), 30)
    try:
        s = json.loads(out)
    except ValueError:
        s = {}
    return {"id": a["id"], "name": a["name"], "signed_in": bool(s.get("loggedIn")), "email": s.get("email", ""),
            "org": s.get("orgName", ""), "plan": s.get("subscriptionType", "")}


@routes.get("/api/accounts")
async def accounts(req):
    m = req.app["mgr"]
    return json_out(await asyncio.gather(*(auth_status(m, a) for a in m.db.get("accounts"))))


@routes.post("/api/accounts")
async def add_account(req):
    """Creates an empty config folder and opens Claude's own sign-in there."""
    name = (await req.json())["name"].strip()[:40]
    if not name:
        raise ValueError("Name the account first.")
    db = req.app["db"]
    aid = uuid.uuid4().hex[:8]
    d = ACCOUNTS / aid
    d.mkdir(parents=True)
    db.set("accounts", [*db.get("accounts"), {"id": aid, "name": name, "dir": str(d)}])
    db.adopt(aid)
    req.app["mgr"].tell_settings()
    return json_out({"id": aid, "term": req.app["terms"].open("login", str(Path.home()), str(d)).id})


@routes.patch("/api/accounts/{id}")
async def edit_account(req):
    db, aid, b = req.app["db"], req.match_info["id"], await req.json()
    if b.get("login"):
        return json_out({"term": req.app["terms"].open("login", str(Path.home()), req.app["mgr"].account_dir(aid)).id})
    db.set("accounts", [{**a, "name": b["name"].strip()[:40] or a["name"]} if a["id"] == aid else a
                        for a in db.get("accounts")])
    req.app["mgr"].tell_settings()
    return json_out({})


def may_visit(req):
    """Whether a device that belongs to an account may switch to the others: with full control, not when it only looks."""
    return req["device"]["role"] != "view" or bool(req.app["db"].get("peer_control"))


@routes.post("/api/accounts/{id}/use")
async def use_account(req):
    m, aid = req.app["mgr"], req.match_info["id"]
    here = req["device"]
    if WHO.get() and not may_visit(req):
        raise PermissionError("This device can only look at chats.")
    a = next((a for a in m.db.get("accounts") if a["id"] == aid), None)
    if not a:
        raise ValueError("That account is no longer here.")
    if not (await auth_status(m, a))["signed_in"]:       # its chats would fail
        return json_out({"signed_in": False})
    if WHO.get():                                        # only what this device sees changes, and only until Parachute restarts
        req.app["auth"].visit(here["hash"], aid)
        asyncio.get_running_loop().call_later(0.3, req.app["hub"].kick, here["hash"])       # it reconnects as that account
        return json_out({"signed_in": True, "settings": m.db.settings(aid)})
    m.use(aid)
    return json_out({"signed_in": True, "settings": m.db.settings()})


@routes.delete("/api/accounts/{id}")
async def drop_account(req):
    """Forgets the account here. Its folder goes to the Recycle Bin, so its history can be recovered."""
    db, aid = req.app["db"], req.match_info["id"]
    if aid == "main":
        raise ValueError("The main account uses your normal Claude Code sign-in and stays.")
    d = Path(req.app["mgr"].account_dir(aid))
    for s in req.app["mgr"].open.values():
        if aid in (s.row["account"], s.ran_as):
            await s.stop()
    m = req.app["mgr"]
    await off(m.rehome, aid)
    db.set("accounts", [a for a in db.get("accounts") if a["id"] != aid])
    m.use(m.account)                                       # Main, if the removed one was in use
    for r in m.views():
        m.hub.send(ch="row", row=r)
    db.forget(aid)
    if d.exists() and d.parent == ACCOUNTS:
        from send2trash import send2trash
        await off(send2trash, str(d))
    for x in db.all("select hash from devices where account=?", aid):
        drop_device(req.app, x["hash"])
    db.run("delete from peers where account=?", aid)
    m.tell_settings()
    return json_out({})


# ---- the other providers ----------------------------------------------------
@routes.get("/api/logins")
async def logins(req):
    """The sign-ins of ChatGPT and Gemini, each asked how it stands. Costs no tokens."""
    pr = req.app["mgr"].providers
    all_ = [(p, x) for p in providers.INSTALL for x in pr.logins(p)]
    got = await asyncio.gather(*(pr.look(p, x["id"], "fresh" in req.query) for p, x in all_))
    return json_out([{"provider": p, "id": x["id"], "name": x["name"], **{k: r.get(k) for k in ("signed_in", "installed", "email", "plan", "error")}}
                     for (p, x), r in zip(all_, got)])


def sign_in(req, p, lid):
    pr = req.app["mgr"].providers
    pr.seen.pop(f"{p}:{lid}", None)
    return req.app["terms"].open("", str(Path.home()), run=(*pr.commands(p), pr.env(p, lid))).id


@routes.post("/api/logins")
async def add_login(req):
    b = await req.json()
    name = str(b.get("name", "")).strip()[:40]
    if not name:
        raise ValueError("Name the account first.")
    lid = req.app["mgr"].providers.add(b["provider"], name)
    return json_out({"id": lid, "term": sign_in(req, b["provider"], lid)})


@routes.patch("/api/logins/{provider}/{id}")
async def edit_login(req):
    p, lid, b = req.match_info["provider"], req.match_info["id"], await req.json()
    pr = req.app["mgr"].providers
    pr.login(p, lid)
    if b.get("login"):
        return json_out({"term": sign_in(req, p, lid)})
    pr.rename(p, lid, str(b.get("name", "")).strip()[:40])
    return json_out({})


@routes.delete("/api/logins/{provider}/{id}")
async def drop_login(req):
    """Forgets a sign-in. Its folder goes to the Recycle Bin; its chats go on with the provider's first one."""
    m, p, lid = req.app["mgr"], req.match_info["provider"], req.match_info["id"]
    if any(s.ran_on == f"{p}:{lid}" and s.status != "idle" for s in m.open.values()):
        raise ValueError("A chat is working on that account. Wait for it to finish.")
    d = m.providers.drop(p, lid)
    for r in m.db.all("select id from sessions where provider=? and login=?", p, lid):
        s = m.get(r["id"])
        await s.stop()
        m.db.update(r["id"], login="main")
        m.push_session(r["id"])
    if d.exists() and d.parent == ACCOUNTS:
        from send2trash import send2trash
        await off(send2trash, str(d))
    return json_out({})


@routes.post("/mcp/{key}/{sid}")
async def tool(req):
    """Parachute's own tool for a program that takes it over HTTP. The key is new with each start and known only to that program."""
    import hmac
    m = req.app["mgr"]
    if not hmac.compare_digest(req.match_info["key"], m.key) or req.headers.get("Origin"):
        raise web.HTTPNotFound()
    s, msg = m.get(req.match_info["sid"]), await req.json()
    r = await window.later(s, msg) if window.slow(msg) else window.reply(s, msg)
    return json_out(r) if r else web.Response(status=202)


# ---- sessions ---------------------------------------------------------------
def remember_folder(db, cwd):
    r = [f for f in db.get("recent_folders") if os.path.normcase(f) != os.path.normcase(cwd)]
    db.set("recent_folders", [cwd, *r][:12])


@routes.post("/api/sessions")
async def new_session(req):
    b, m = await req.json(), req.app["mgr"]
    cwd = files.norm(b["cwd"])
    if not cwd.is_dir():
        raise ValueError(f"Folder not found: {cwd}")
    if not projects.is_plain(cwd):
        remember_folder(m.db, str(cwd))
    opts = {k: b[k] for k in ("provider", "login", "model", "effort", "mode", "lean", "reach") if k in b}
    return json_out(m.create(cwd, b.get("account") or "", **opts))


@routes.post("/api/sessions/{id}/parallel")
async def parallel(req):
    b, m = await req.json(), req.app["mgr"]
    thread = [{"q": str(x.get("q", "")), "a": str(x.get("a", ""))} for x in b.get("thread") or []]
    cwd = str(files.norm(b["cwd"])) if b.get("cwd") else ""
    if req.match_info["id"] == "new" and not Path(cwd or "?").is_dir():
        raise ValueError("Open a folder first.")
    return json_out(m.parallel(req.match_info["id"], str(b.get("passage", "")), str(b.get("source", "")), thread,
                               bool(b.get("keep", True)), cwd))


@routes.post("/api/sessions/{id}/fresh")
async def fresh(req):
    """A new chat from the summary that was written before the cache expired."""
    return json_out(req.app["mgr"].fresh(req.match_info["id"], str((await req.json()).get("model") or "")))


@routes.post("/api/sessions/{id}/{what:clear|recover}")
async def clear(req):
    m, sid = req.app["mgr"], req.match_info["id"]
    await getattr(m.get(sid), req.match_info["what"])()
    return json_out(m.view(sid))


@routes.get("/api/history")
async def past(req):
    m = req.app["mgr"]
    known = {x for r in m.db.all("select id, claude_id, cleared from sessions") for x in transcripts(r)}
    folders = [(m.account, m.config_dir(m.account))]       # each account has its own past
    return json_out(await off(history.recent, folders, known))


@routes.post("/api/history/open")
async def adopt(req):
    b, m = await req.json(), req.app["mgr"]
    path = files.norm(b["path"])
    roots = [(m.config_dir(a["id"]) / "projects").resolve() for a in m.db.get("accounts")]
    if path.suffix != ".jsonl" or not any(path.resolve().is_relative_to(r) for r in roots):
        raise ValueError("Not a Claude conversation.")
    sid = str(uuid.UUID(path.stem))
    evs = await off(history.events, path)
    row = m.create(b["cwd"], "", b["title"][:80], sid=sid, started=1)
    m.db.update(sid, resume_path=str(path))
    for e in evs:
        m.db.add_event(sid, e)
    return json_out(row)


@routes.get("/api/sessions/{id}/events")
async def session_events(req):
    m, sid = req.app["mgr"], req.match_info["id"]
    s = m.get(sid)
    return json_out({"events": m.db.events(sid, int(req.query.get("before", 0))),
                     "live": s.live, "perms": list(s.perms.values()), "row": m.view(sid), "runs": m.runs.of(sid)})


@routes.get("/api/sessions/{id}/files")
async def session_files(req):
    return json_out(await off(made.of, req.app["db"], req.match_info["id"]))


@routes.patch("/api/sessions/{id}")
async def edit_session(req):
    m, sid, b = req.app["mgr"], req.match_info["id"], await req.json()
    s = m.get(sid)
    if {"provider", "login", "account", "model"} & b.keys():
        s.drop_later()
    if b.get("provider", s.row["provider"]) == "local" or str(b.get("model", "")).startswith("local:"):
        if b.get("go"):
            raise ValueError("Send a message to load a local model.")
    if (s.row["provider"] == "local" or b.get("provider") == "local") and {"provider", "model"} & b.keys():
        if s.status != "idle" or s.agents:
            raise ValueError("Wait for this reply to finish before switching local models.")
    if "title" in b:
        m.db.update(sid, title=b["title"].strip()[:120] or "Untitled")
    if "pinned" in b:
        m.db.update(sid, pinned=int(bool(b["pinned"])))
    if "unread" in b:                                        # 2: marked by hand, which only opening the chat ends
        m.db.update(sid, unseen=2 if b["unread"] else 0)
    if "autocontinue" in b:
        m.db.update(sid, autocontinue=int(bool(b["autocontinue"])))
    if "reach" in b:                                         # its process takes it over at the next message, see start()
        if b["reach"] not in reach.MODES:
            raise ValueError("Web reach is off, ask or auto")
        m.db.update(sid, reach=b["reach"])
    if "archived" in b:
        m.db.update(sid, archived=int(bool(b["archived"])))
        await s.stop()
    if "fallback" in b:
        to = {k: str(v) for k, v in (b["fallback"] or {}).items() if k in ("provider", "login", "account", "model", "effort")}
        if to.get("provider") == "local" or to.get("model", "").startswith("local:"):
            raise ValueError("Local models need a message to start.")
        m.db.update(sid, fallback=json.dumps(to) if to else "")
    live = {k: b[k] for k in ("provider", "login", "model", "effort", "mode", "account", "lean") if k in b}
    if "mode" in live and live["mode"] not in MODES:
        raise ValueError("Unknown permission mode")
    if "account" in live:
        m.account_dir(live["account"])
        if s.status != "idle":
            raise ValueError("Wait for this reply to finish, then switch accounts.")
    if live and {"provider", "login"} & set(live) and (s.status != "idle" or s.agents):
        same = {**s.row, **live} == s.row or live.get("provider") == s.row["provider"] and "login" not in live
        s.then = None if same else {**live, "go": bool(b.get("go"))}         # made as soon as this turn has ended
    elif live:
        await s.configure(**live)
    if b.get("go") and s.status == "idle":                   # "continue with" after a limit
        s.go_on()
    m.push_session(sid)
    return json_out(m.view(sid))


@routes.delete("/api/sessions/{id}")
async def delete_session(req):
    m, sid = req.app["mgr"], req.match_info["id"]
    await m.runs.forget(sid)
    await m.erase(sid)
    return json_out({})


@routes.get("/api/sessions/{id}/agents")
async def agent_map(req):
    m, sid = req.app["mgr"], req.match_info["id"]
    s = m.get(sid)
    evs = m.db.events(sid, limit=20000, kinds=("user", "tool", "done", "agent"))
    return json_out({"turns": agents.graph(evs, {x for a in s.agents.values() for x in (a["id"], a["task"])}), "live": list(s.agents.values()),
                     "asking": [p["agent"] for p in s.perms.values() if p["agent"]]})


@routes.post("/api/sessions/{id}/agents")
async def agent_act(req):
    """Send agents (through the chat, so Claude can use what they find) or stop one."""
    s, b = req.app["mgr"].get(req.match_info["id"]), await req.json()
    if b.get("stop"):
        if b["stop"] not in s.agents:
            raise ValueError("That agent has already finished.")
        await s.control("stop_task", task_id=b["stop"])
        return json_out({})
    if s.row["provider"] == "local":
        raise ValueError("Local models support text chat only.")
    text = agents.deploy(b["jobs"], bool(b.get("team")))
    if s.row["title"] == "New session":
        s.m.db.update(s.id, title="Agents: " + " ".join(next(j["task"] for j in b["jobs"] if j["task"].strip()).split())[:50])
    asyncio.ensure_future(s.send(text, now=True))
    return json_out({})


# ---- red teams and swarms ---------------------------------------------------
def its_run(req):
    """The run a request names, if it belongs to the account of this device."""
    r = req.app["mgr"].runs.get(req.match_info["id"])
    mine(req.app, r.chat)
    return r


@routes.get("/api/sessions/{id}/runs")
async def run_form(req):
    return json_out(await req.app["mgr"].runs.form(req.match_info["id"]))


@routes.post("/api/sessions/{id}/runs")
async def new_run(req):
    b = await req.json()
    r = req.app["mgr"].runs.new(req.match_info["id"], b.get("kind"), b.get("task"), b.get("options"), str(b.get("folder") or ""))
    return json_out(r.view())


@routes.get("/api/runs/{id}")
async def one_run(req):
    return json_out(its_run(req).view())


@routes.post("/api/runs/{id}")
async def act_run(req):
    return json_out(await req.app["mgr"].runs.act(its_run(req).id, await req.json()))


@routes.get("/api/runs/{id}/diff")
async def run_diff(req):
    return json_out({"diff": await req.app["mgr"].runs.diff(its_run(req).id, req.query.get("who", ""))})


@routes.delete("/api/runs/{id}")
async def drop_run(req):
    await req.app["mgr"].runs.drop(its_run(req).id)
    return json_out({})


@routes.post("/api/sessions/{id}/queue")
async def queue_send(req):
    """Send a waiting message now, or all of them."""
    s, b = req.app["mgr"].get(req.match_info["id"]), await req.json()
    asyncio.ensure_future(s.push(b.get("id")))
    return json_out({})


@routes.delete("/api/sessions/{id}/queue/{qid}")
async def queue_drop(req):
    """Take a waiting message out. The answer holds all of it, for editing."""
    m, sid = req.app["mgr"], req.match_info["id"]
    m.get(sid)
    return json_out(m.unqueue(sid, int(req.match_info["qid"])) or {})


@routes.get("/api/sessions/{id}/context")
async def context(req):
    s = req.app["mgr"].get(req.match_info["id"])
    await s.wake()
    return json_out(await s.control("get_context_usage"))


# ---- quick asks -------------------------------------------------------------
@routes.post("/api/ask")
async def quick(req):
    b, m = await req.json(), req.app["mgr"]
    kind = "orchestrator" if b.get("orchestrator") else b.get("kind", "explain")
    if kind not in ask.SYSTEM or kind in ("clean", "monitor"):
        raise ValueError("Unknown kind")
    res = web.StreamResponse(headers={"Content-Type": "application/x-ndjson", "Cache-Control": "no-store"})
    await res.prepare(req)

    async def out(**o):
        await res.write((json.dumps(o, ensure_ascii=False) + "\n").encode())
    try:
        s = None
        if b.get("side"):                       # answered with the conversation's own context
            mine(req.app, b["side"])
            s = m.get(b["side"])
        if kind == "orchestrator":
            if not s or not (s.row["started"] or (s.proc and s.proc.returncode is None and not s.stopping)):
                raise ValueError("The orchestrator has not started yet.")
            if s.row["provider"] == "local" or s.ran_on == "local:":
                raise ValueError("Local models do not support side questions. Your question stayed on this device.")
        if s:
            hist = "\n\n".join(f"Earlier question: {h['q']}\nYour answer: {h['a']}" for h in (b.get("history") or [])[-6:]
                               if isinstance(h, dict) and h.get("q") and h.get("a"))
            if kind == "orchestrator":
                q = (f"{ask.SYSTEM['orchestrator']}\n\n<live_agent_state>\n{str(b.get('text') or '')[:24000]}\n</live_agent_state>\n\n"
                     + (f"{hist}\n\n" if hist else "") + f"Question: {b['question']}")
            else:
                q = f"About this passage:\n\n{b['text'][:20000]}\n\n{b['question']}" if b.get("text") else b["question"]
            await out(d=await s.side(q))
        else:
            account = b.get("account") or m.account
            body = {k: b[k] for k in ("text", "question", "context", "source", "history") if b.get(k)}
            body.setdefault("text", "")
            async for x in ask.ask(m.claude, m.db.get("ask_model", account), m.account_dir(account), kind, body):
                if isinstance(x, dict):
                    m.db.add_turn(b.get("sid") or "", account, "ask", x)
                    await out(cost=sum(u.get("costUSD", 0) for u in x.values()),
                              output=sum(u.get("outputTokens", 0) for u in x.values()))
                else:
                    await out(d=x)
    except ConnectionResetError:
        return res
    except Exception as e:
        await out(error=str(e) or "The question failed.")
    await res.write_eof()
    return res


# ---- voice and pictures -----------------------------------------------------
@routes.post("/api/upload")
async def upload(req):
    """A file from the chat bar, streamed to disk under its own name, so Claude can read it by path whatever its size."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(req.query.get("name", "")).strip(" ."))[:150] or "file"
    folder = UPLOADS / uuid.uuid4().hex[:10]
    folder.mkdir(parents=True)
    path = folder / name
    try:
        with open(path, "wb") as f:
            async for chunk in req.content.iter_chunked(1 << 20):
                f.write(chunk)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return json_out({"path": str(path), "size": path.stat().st_size})


# The newest photo of an iPhone or iPad: the page asks for an address, an Apple Shortcut posts the photo there, the page collects it.
# The Shortcut is not signed in, so the address is the permission: unguessable, for one photo, for a few minutes.
PHOTOS = {}                                      # token -> [until, the device that asked, type, bytes]


@routes.post("/api/lastphoto")
async def photo_wanted(req):
    me, now = req["device"]["hash"], time.time()
    for k in [k for k, p in PHOTOS.items() if p[0] < now or p[1] == me]:
        del PHOTOS[k]
    token = secrets.token_urlsafe(24)
    PHOTOS[token] = [now + 180, me, "", None]
    return json_out({"token": token})


@routes.post("/photo/{token}")
async def photo_in(req):
    p = PHOTOS.get(req.match_info["token"])
    if not p or p[0] < time.time() or p[3]:
        return web.Response(status=404, text="This address has been used or is too old. Start from Parachute.")
    b = await req.read()
    kind = images.kind(b)
    if not kind:
        return web.Response(status=400, text="No photo arrived. In the shortcut, set Request Body to File and choose Latest Photos.")
    p[2:] = kind, b
    return web.Response(text="Sent to Parachute.")


@routes.get("/api/lastphoto/{token}")
async def photo_out(req):
    token = req.match_info["token"]
    p = PHOTOS.get(token)
    if not p or p[0] < time.time() or p[1] != req["device"]["hash"]:
        raise FileNotFoundError("photo")
    if not p[3]:
        return web.Response(status=204)
    del PHOTOS[token]
    return web.Response(body=p[3], content_type=p[2], headers={"Cache-Control": "no-store"})


@routes.post("/api/voice")
async def dictate(req):
    """Audio in, text out. Whisper runs here; only the text goes to the tidy-up, if that is on."""
    m = req.app["mgr"]
    audio = await req.read()
    words = []
    if req.query.get("cwd"):
        words = [e["name"] for e in (await off(files.tree, req.query["cwd"]))["entries"] if not e["dim"]][:40]
    text = await off(voice.transcribe, audio, words)
    if len(text.split()) > 3 and m.db.get("voice_clean"):
        account, out = req.query.get("account") or m.account, ""
        try:
            async for x in ask.ask(m.claude, m.db.get("ask_model", account), m.account_dir(account), "clean",
                                   {"text": text, "question": ""}):
                if isinstance(x, dict):
                    m.db.add_turn("", account, "voice", x)
                else:
                    out += x
        except RuntimeError:
            out = ""                            # offline or at a limit: the plain transcript still works
        text = out.strip() or text
    return json_out({"text": text})


@routes.get("/api/voice")
async def voice_ready(req):
    return json_out({"ready": voice.ready() or (DATA / "models").exists()})


@routes.get("/api/image/{sid}/{name}")
async def image(req):
    return web.FileResponse(images.path(req.match_info["sid"], req.match_info["name"]),
                            headers={"Cache-Control": "private, max-age=31536000, immutable"})


# ---- projects ---------------------------------------------------------------
@routes.get("/api/projects")
async def get_projects(req):
    if p := req.query.get("path"):
        return json_out(await off(projects.view, p))
    return json_out(await off(projects.listing))


@routes.post("/api/projects")
async def project_act(req):
    b = await req.json()
    if b["op"] in ("create", "update"):
        v = await off(projects.create, b["name"]) if b["op"] == "create" else await off(projects.update, b["path"], b)
        if b["op"] == "create" and b.get("folders"):
            v = await off(projects.update, v["path"], {"folders": b["folders"]})
        if "name" in b:
            req.app["hub"].send(ch="projects", projects=await off(projects.listing))
        return json_out(v)
    if b["op"] == "add":
        await off(projects.add_file, b["path"], b["name"], b["data"])
        return json_out(await off(projects.view, b["path"]))
    if b["op"] == "delete":
        return json_out(await delete_project(req.app, b["path"]))
    raise ValueError("Unknown operation")


async def delete_project(app, path):
    """The project folder (instructions, reference files) goes to the Recycle Bin; linked folders are not touched.
    Its chats are archived, so their record stays. Refused while one of them is working, so nothing is cut off."""
    m, p = app["mgr"], projects.check(path)
    root, norm = os.path.normcase(str(p)), lambda c: os.path.normcase(os.path.normpath(c or "."))
    chats = [r["id"] for r in m.db.all("select id, cwd from sessions") if (c := norm(r["cwd"])) == root or c.startswith(root + os.sep)]
    busy = [sid for sid in chats if sid in m.open and (m.open[sid].status != "idle" or m.open[sid].agents)]
    if busy:
        raise ValueError("A chat in this project is still working. Let it finish or stop it, then delete the project.")
    for sid in chats:
        if sid in m.open:
            await m.open[sid].stop()                     # an idle process there holds the folder open
        m.db.update(sid, archived=1)
        m.push_session(sid)
    from send2trash import send2trash
    await off(send2trash, str(p))
    app["hub"].send(ch="projects", projects=await off(projects.listing))
    return {"archived": len(chats)}


# ---- files ------------------------------------------------------------------
@routes.get("/api/tree")
async def tree(req):
    return json_out(await off(files.tree, req.query["path"]))


@routes.get("/api/file")
async def read_file(req):
    return json_out(await off(files.read, req.query["path"]))


@routes.get("/api/locate")
async def locate(req):
    return json_out(await off(files.locate, req.query["target"], req.query["base"]))


@routes.put("/api/file")
async def write_file(req):
    b = await req.json()
    r = await off(files.write, b["path"], b["text"], b.get("version"), b.get("encoding") or "utf-8")
    req.app["hub"].send(ch="file", path=str(files.norm(b["path"])), version=r["version"])
    return json_out(r)


@routes.post("/api/fs")
async def fs(req):
    b = await req.json()
    p = files.norm(b["path"])
    if b["op"] == "mkdir":
        p.mkdir()
    elif b["op"] == "touch":
        p.touch(exist_ok=False)
    elif b["op"] == "rename":
        dst = p.with_name(Path(b["name"]).name)
        if dst.exists():
            raise FileExistsError(f"{dst.name} already exists.")
        p.rename(dst)
        p = dst
    elif b["op"] == "trash":
        from send2trash import send2trash
        await off(send2trash, str(p))
    elif b["op"] == "stat":
        return json_out({"version": files.version(p)})
    else:
        raise ValueError("Unknown operation")
    return json_out({"path": str(p)})


@routes.get("/api/find")
async def find(req):
    return json_out(await off(files.find, req.query["root"], req.query.get("q", "")))


@routes.get("/api/names")
async def names(req):
    return json_out(await off(files.names, req.query["root"], req.query.get("q", ""), req.query.get("dirs") == "1"))


@routes.get("/api/grep")
async def grep(req):
    return json_out(await off(files.grep, req.query["root"], req.query["q"], req.query.get("glob", "")))


def vscode():
    exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe"
    if exe.exists():
        return str(exe)
    c = shutil.which("code")
    return str(Path(c).parent.parent / "Code.exe") if c else None


@routes.post("/api/open")
async def open_with(req):
    b = await req.json()
    p, how = files.norm(b["path"]), b["how"]
    if not p.exists():
        raise FileNotFoundError(str(p))
    if how == "vscode":
        exe = vscode()
        if not exe:
            raise ValueError("VS Code is not installed.")
        subprocess.Popen([exe, "-g", f"{p}:{int(b.get('line') or 1)}"] if p.is_file() else [exe, str(p)],
                         env={k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"})
    elif how == "reveal":
        subprocess.Popen(["explorer", f"/select,{p}"] if p.is_file() else ["explorer", str(p)])
    elif how == "browser" and p.suffix.lower() in files.OPENABLE:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{PORT}{files.raw_url(p)}")
    elif how == "app" and p.suffix.lower() in files.OPENABLE:     # never launches programs or scripts
        os.startfile(p)
    else:
        raise ValueError("Parachute does not open that kind of file outside the app.")
    return json_out({})


@routes.get("/raw/{sig}/{folder}/{rel:.+}")
async def raw(req):
    link = [req.match_info[k] for k in ("sig", "folder", "rel")]
    p = files.resolve_raw(*link)
    ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype.endswith(("json", "xml")):
        ctype += "; charset=utf-8"
    h = {"Content-Type": ctype, "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
         "Referrer-Policy": "no-referrer"}
    if files.saves(*link):
        h["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(p.name)
    elif p.suffix.lower() != ".pdf":
        # Opaque origin: a previewed page can run, but can never act as Parachute.
        h["Content-Security-Policy"] = "sandbox allow-scripts allow-forms allow-popups allow-modals"
    if p.suffix.lower() in (".js", ".mjs", ".css", ".json", ".wasm", ".woff", ".woff2", ".ttf", ".otf"):
        h["Access-Control-Allow-Origin"] = "*"                    # module scripts and fonts need it
    return web.FileResponse(p, headers=h)


# ---- slides and office ------------------------------------------------------
@routes.get("/api/slides")
async def get_slides(req):
    p = files.norm(req.query["path"])
    d = await off(slides.outline, p)
    try:
        folder = await slides.render(p)
        for s in d["slides"]:
            f = folder / f"{s['n']}.png"
            s["img"] = files.raw_url(f) if f.exists() else ""
    except (RuntimeError, OSError) as e:
        d["warning"] = str(e)
    return json_out({**d, "version": files.version(p)})


@routes.put("/api/slides")
async def edit_slide(req):
    b = await req.json()
    p = files.norm(b["path"])
    if b.get("version") and files.version(p) != b["version"]:
        raise FileExistsError("This deck changed on disk since you opened it. Reload it first.")
    await off(slides.edit, p, int(b["slide"]), int(b["shape"]), b["text"])
    req.app["hub"].send(ch="file", path=str(p), version=files.version(p))
    return json_out({"version": files.version(p)})


@routes.get("/api/office")
async def get_office(req):
    p = files.norm(req.query["path"])
    if p.suffix.lower() == ".docx":
        return json_out({"html": await off(office.docx_html, p)})
    return json_out({"sheets": await off(office.workbook, p)})


# ---- git and GitHub ---------------------------------------------------------
@routes.get("/api/git/{what}")
async def git_get(req):
    q, w = req.query, req.match_info["what"]
    cwd = str(files.norm(q["cwd"]))
    if w == "status":
        return json_out(await gitops.status(cwd))
    if w == "diff":
        return json_out({"diff": await gitops.diff(cwd, q.get("path", ""), q.get("staged") == "1",
                                                   q.get("untracked") == "1",
                                                   q["commit"] if re.fullmatch(r"[0-9a-f]{4,40}", q.get("commit", "")) else "")})
    if w == "github":
        return json_out(await gitops.github(cwd))
    if w == "pr":
        return json_out(await gitops.pr(cwd, q["n"]))
    if w == "issue":
        return json_out(await gitops.issue(cwd, q["n"]))
    raise web.HTTPNotFound()


@routes.post("/api/git/{what}")
async def git_post(req):
    b, w = await req.json(), req.match_info["what"]
    cwd = str(files.norm(b["cwd"]))
    if w == "act":
        await gitops.act(cwd, b["action"], b.get("paths") or (), b.get("message", ""), b.get("branch", ""))
        return json_out(await gitops.status(cwd))
    if w == "pr":
        return json_out({"url": await gitops.create_pr(cwd, b["title"], b.get("body", ""), b.get("draft"))})
    if w == "comment":
        await gitops.comment(cwd, b["kind"], b["n"], b["body"])
        return json_out({})
    raise web.HTTPNotFound()


# ---- skills -----------------------------------------------------------------
@routes.get("/api/skills")
async def get_skills(req):
    return json_out({"installed": await off(skills.installed), "catalog": skills.catalog()})


@routes.post("/api/skills")
async def skill_action(req):
    b = await req.json()
    op = b["op"]
    if op == "look":
        return json_out(await off(skills.look, b["source"]))
    if op == "install":
        await off(skills.install, b["repo"], b["path"])
    elif op == "toggle":
        await off(skills.toggle, b["name"], bool(b["on"]))
    elif op == "remove":
        await off(skills.remove, b["name"])
    else:
        raise ValueError("Unknown operation")
    return json_out(await off(skills.installed))


# ---- usage ------------------------------------------------------------------
def local_desktop(req):
    return req.remote in ("127.0.0.1", "::1") and not away(req) and req["device"]["role"] != "view"


@routes.get("/api/local-models")
async def local_catalog(req):
    db = req.app["db"]
    account = db.get("account")
    models = await off(local_models.catalog)
    totals = db.local_usage(account)
    for model in models:
        model["tokens"] = totals.get(model["id"], 0)
    return json_out({"models": models, "loaded": next((m["id"] for m in models if m.get("loaded")), ""),
                     "desktop": local_desktop(req), "engine": local_setup.ready()})


@routes.post("/api/local-models/{action}")
async def manage_local(req):
    if not local_desktop(req):
        raise PermissionError("Manage local models on the host computer.")
    action = req.match_info["action"]
    if action == "folder":
        local_models.MODELS.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer.exe", str(local_models.MODELS)])
    elif action == "install":
        await off(local_setup.install)
    else:
        raise web.HTTPNotFound()
    return json_out({})


@routes.get("/api/usage")
async def usage(req):
    db = req.app["db"]
    days = int(req.query.get("days", 30))
    since = time.time() - 86400 * days if days > 0 else 0               # 0 is all time
    who = req.query.get("account", "")                                  # empty is every account
    cols = "sum(input) input, sum(output) output, sum(cache_read) cache_read, sum(cache_write) cache_write, sum(cost) cost"
    return json_out({
        "priced": rates.now["at"],                                      # when the prices of ChatGPT and Gemini were last checked
        "days": db.all(f"select date(ts,'unixepoch','localtime') day, {cols} from turns where ts>? and ? in ('', account) group by day order by day", since, who),
        "models": db.all(f"select model, {cols} from turns where ts>? and ? in ('', account) group by model order by cost desc", since, who),
        "accounts": db.all(f"select account, {cols} from turns where ts>? and ? in ('', account) group by account order by cost desc", since, who),
        "sessions": db.all(f"select t.sid, coalesce(s.title, case when t.sid='' then 'Quick asks' else 'Deleted session' end) title, {cols} "
                           "from turns t left join sessions s on s.id=t.sid where ts>? and ? in ('', t.account) group by t.sid order by cost desc limit 12", since, who),
        "kinds": db.all(f"select kind, count(*) n, {cols} from turns where ts>? and ? in ('', account) group by kind", since, who),
        "efforts": db.all("select effort, count(*) n, sum(calls) calls, sum(agent_calls) agent_calls from turn_info where ts>? and ? in ('', account) "
                          "group by effort order by calls desc", since, who),
        "rebuilds": db.all("select cause, model, count(*) n, sum(tokens) tokens from rebuilds where ts>? and ? in ('', account) "
                           "group by cause, model order by tokens desc", since, who)})


@routes.get("/api/compact-at")
async def compact_at(req):
    return json_out({"at": await req.app["limits"].compact_at()})


@routes.get("/api/limits")
async def plan_limits(req):
    db = req.app["db"]
    today = {r["account"]: r for r in db.all("select account, sum(output) output, sum(cost) cost from turns where "
                                             "date(ts,'unixepoch','localtime')=date('now','localtime') group by account")}
    return json_out({"accounts": await req.app["limits"].get("fresh" in req.query), "today": today})


# ---- devices ----------------------------------------------------------------
def drop_device(app, k):
    app["auth"].revoke(k)
    app["hub"].kick(k)


@routes.post("/api/me")
async def name_me(req):
    """An iPad's browser says it is a Mac. The page knows better; a name someone chose is left alone."""
    if (await req.json()).get("name") == "iPad" and req["device"].get("name") == "Mac":
        req.app["auth"].change(req["device"]["hash"], name="iPad")
    return json_out({"ok": True})


@routes.get("/api/devices")
async def devices(req):
    """Paired phones and computers, the other computers this one looks at, and the link that carries both."""
    a, me = req.app, WHO.get()
    link = await off(phone.secure)
    if link.get("on") and set(link["hosts"]) != set(a["db"].get("allowed_hosts")):
        a["db"].set("allowed_hosts", link["hosts"])
    there = link.pop("others", {})
    return json_out({"link": link, "me": req["device"]["hash"],
                     "peers": [{**p, "online": there.get(urlsplit(p["url"]).hostname, False)} for p in a["peers"].listing()],
                     "devices": a["db"].all("select hash,name,created,seen,role,account from devices "
                                            "where ?='' or account=? order by seen desc", me, me)})


@routes.post("/api/devices")
async def device_act(req):
    a, b = req.app, await req.json()
    op, db = b["op"], a["db"]
    if op == "link":
        st = await off(phone.enable, bool(b["on"]))
        db.set("allowed_hosts", st.get("hosts", []))
        return json_out(st)
    if op == "code":
        st = await off(phone.secure)
        if not st.get("on"):
            raise ValueError("Turn on the link first.")
        db.set("allowed_hosts", st["hosts"])
        me = a["mgr"].account
        if b.get("role") == "view":
            return json_out({"url": f"{st['url']}/connect#{a['auth'].code('Computer', role='view', account=me)}"})
        url = f"{st['url']}/pair?code={a['auth'].code('Phone', account=me)}"
        return json_out({"url": url, "qr": phone.qr(url)})
    if op == "revoke":
        drop_device(a, b["hash"])
    elif op == "rename":
        a["auth"].change(b["hash"], name=b["name"].strip()[:60] or "Device")
    elif op == "move":
        a["mgr"].account_dir(b["account"])
        a["auth"].change(b["hash"], account=b["account"])
        a["hub"].kick(b["hash"])                              # it reconnects and loads the other account's chats
    elif op == "connect":
        return json_out({"id": await a["peers"].connect(b["link"])})
    elif op == "peer_rename":
        a["peers"].one(b["id"])
        db.run("update peers set name=? where id=?", b["name"].strip()[:60] or "Computer", b["id"])
    elif op == "peer_drop":
        await a["peers"].drop(b["id"])
    else:
        raise ValueError("Unknown operation")
    return json_out({})


@routes.get("/api/push")
async def push_key(req):
    return json_out({"key": notify.b64(notify.point(notify.signer().public_key()))})


@routes.post("/api/push")
async def push_here(req):
    """The device that asks wants notifications, or no more of them."""
    sub = (await req.json())["sub"]
    req.app["db"].run("update devices set push=? where hash=?", json.dumps(notify.checked(sub)) if sub else "", req["device"]["hash"])
    return json_out({})


# ---- terminals --------------------------------------------------------------
@routes.post("/api/terms")
async def new_term(req):
    b, a = await req.json(), req.app
    resume = str(uuid.UUID(b["resume"])) if b.get("resume") else ""
    t = a["terms"].open("claude" if b.get("kind") == "claude" else "shell", str(files.norm(b["cwd"])),
                        a["mgr"].account_dir(b.get("account") or a["mgr"].account), resume)
    return json_out({"id": t.id, "title": t.title})


@routes.delete("/api/terms/{id}")
async def end_term(req):
    if t := req.app["terms"].items.get(req.match_info["id"]):
        await off(t.close)
    return json_out({})


@routes.get("/ws/term/{id}")
async def term_ws(req):
    t = req.app["terms"].items[req.match_info["id"]]
    ws = web.WebSocketResponse(heartbeat=30, max_msg_size=4_000_000, compress=away(req))
    await ws.prepare(req)
    q = asyncio.Queue()
    if t.buf:
        await ws.send_str(t.buf)
    t.clients.add(q)

    async def pump():
        while (s := await q.get()) is not None:
            while not q.empty() and len(s) < 100_000:          # batch bursts into one frame
                n = q.get_nowait()
                if n is None:
                    await ws.send_str(s)
                    s = None
                    break
                s += n
            if s is None:
                break
            await ws.send_str(s)
        await ws.close()
    task = asyncio.ensure_future(pump())
    try:
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                b = json.loads(msg.data)
                if "d" in b:
                    await off(t.write, b["d"])
                elif "cols" in b:
                    t.resize(int(b["cols"]), int(b["rows"]))
    finally:
        t.clients.discard(q)
        task.cancel()
    return ws


# ---- live channel -----------------------------------------------------------
SEEN = deque(maxlen=500)                         # messages taken in, so one sent again after a lost link counts once


@routes.get("/ws")
async def live(req):
    a = req.app
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=40_000_000, compress=away(req))
    await ws.prepare(req)
    c = a["hub"].add(ws, WHO.get(), req["device"]["hash"])

    async def pump():
        while True:
            await ws.send_str(await c.q.get())
    task = asyncio.ensure_future(pump())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            b = json.loads(msg.data)
            try:
                if b["do"] == "ping":                           # a phone asks whether the link outlived its sleep
                    await ws.send_str('{"ch": "pong"}')
                    continue
                if cid := b.get("cid"):
                    await ws.send_str(json.dumps({"ch": "got", "cid": cid}))
                    if cid in SEEN:
                        continue
                    SEEN.append(cid)
                if b["do"] == "watch":                          # the chats on its screen, none while it is hidden
                    new, c.focus = set(b["sids"]) - c.watch, bool(b.get("focus"))
                    c.watch = set(b["sids"])
                    if c.focus:
                        a["mgr"].saw(c.watch, WHO.get())
                    for sid in new:                             # what was written so far of a reply in progress
                        if (s := a["mgr"].open.get(sid)) and s.live and WHO.get() in ("", a["mgr"].owner(sid)):
                            a["hub"].put(ws, c, json.dumps({"ch": "live", "sid": sid, "start": s.live["kind"], "name": s.live["name"],
                                                            "d": s.live["text"]}, ensure_ascii=False))
                    continue
                mine(a, b["sid"])
                s = a["mgr"].get(b["sid"])
                if b["do"] == "send":
                    expected = s.row["model"] if s.row["provider"] == "local" else None
                    if b.get("local_model") != expected:
                        raise ValueError("The model changed. Check the selected model and send again.")
                    asyncio.ensure_future(s.send(b.get("text", ""), b.get("images") or (), b.get("refs") or (), now=bool(b.get("now")),
                                                      expected_local=expected))
                elif b["do"] == "interrupt":
                    asyncio.ensure_future(s.interrupt())
                elif b["do"] == "answer":
                    s.answer(b["rid"], bool(b["allow"]), b.get("message", ""), b.get("updated"), bool(b.get("always")))
            except (KeyError, ValueError, web.HTTPNotFound) as e:
                await ws.send_str(json.dumps({"ch": "error", "text": f"{e}"}))
    finally:
        a["hub"].drop(ws)
        task.cancel()
    return ws


# ---- app --------------------------------------------------------------------
def away(req):
    """Whether the answer crosses a network. On this computer compressing only costs time."""
    return req.host.split(":")[0] not in ("127.0.0.1", "localhost")


ZIPPED = {}                                      # file -> (its version, its bytes compressed), for phones


def zipped(req):
    """Scripts and styles for a phone: a third of the size, and nothing at all when it has them already."""
    root = {"js": WEB / "js", "css": WEB / "css", "vendor": VENDOR}[req.path.split("/")[1]]
    p = (root / req.match_info["filename"]).resolve()
    if not p.is_relative_to(root.resolve()) or p.suffix not in (".js", ".css", ".svg", ".json") or not p.is_file():
        return None
    v = p.stat().st_mtime_ns
    if ZIPPED.get(p, (0,))[0] != v:
        ZIPPED[p] = v, gzip.compress(p.read_bytes(), 6)
    tag = f'"{v:x}"'
    if req.headers.get("If-None-Match") == tag:
        return web.Response(status=304, headers={"ETag": tag})
    return web.Response(body=ZIPPED[p][1], headers={"ETag": tag, "Content-Encoding": "gzip", "Vary": "Accept-Encoding",
                                                    "Content-Type": mimetypes.guess_type(p.name)[0] or "text/plain"})


@web.middleware
async def static_cache(req, handler):
    small = away(req) and "gzip" in req.headers.get("Accept-Encoding", "")
    res = small and req.path.startswith(("/js/", "/css/", "/vendor/")) and await off(zipped, req) or await handler(req)
    if small and req.path.startswith("/api/") and type(res) is web.Response and res.body and len(res.body) > 1400 \
            and res.content_type == "application/json":
        res.enable_compression()
    if req.path.startswith("/vendor/"):
        res.headers["Cache-Control"] = "public, max-age=604800"
    elif req.path.startswith(("/js/", "/css/")):
        res.headers["Cache-Control"] = "no-cache"
    return res


async def hang_up(app):
    for ws in [*app["hub"].clients, *app.get("relays", ())]:
        asyncio.ensure_future(ws.close(code=1001, message=b"restarting"))


def make_app():
    claude = find_claude()
    if not claude:
        raise SystemExit("Claude Code is not installed. See https://code.claude.com/docs")
    app = web.Application(middlewares=[guard, static_cache], client_max_size=60 * 1024 * 1024)
    app["db"] = db = Store()
    app["hub"] = Hub()
    app["auth"] = phone.Auth(db)
    app["mgr"] = m = Manager(db, app["hub"], claude)
    m.catalog = db.get("catalog") or m.catalog
    app["limits"] = m.limits = limits.Limits(m)
    app["terms"] = Terminals(app["hub"], claude)
    app["peers"], app["relays"] = peers.Peers(db), set()
    app["stop"], app["again"] = asyncio.Event(), False
    skills.ensure()
    app.add_routes(routes)
    app.add_routes(peers.routes)
    app.router.add_static("/js", WEB / "js")
    app.router.add_static("/css", WEB / "css")
    app.router.add_static("/vendor", VENDOR)
    for f in ("sw.js", "manifest.webmanifest", "icon.svg", "icon-180.png", "icon-512.png", "locked.html"):
        app.router.add_get("/" + f, lambda r, f=f: web.FileResponse(WEB / f))

    async def life(app):
        t, prices = asyncio.ensure_future(m.reap()), asyncio.ensure_future(rates.keep(db))
        asyncio.ensure_future(off(bootstrap.heal))
        yield
        t.cancel()
        prices.cancel()
        app["terms"].close()
        await app["peers"].close()
        await m.close()
        await local_models.shutdown()
    app.cleanup_ctx.append(life)
    app.on_shutdown.append(hang_up)
    return app


async def main():
    app = make_app()
    # An open page never hangs up by itself, and a sleeping phone does not answer, so stopping must not wait for them.
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
    await runner.setup()
    for n in range(40):                          # after a restart the old server may still hold the port for a moment
        try:
            await web.TCPSite(runner, "127.0.0.1", PORT, reuse_address=False).start()
            break
        except OSError:
            if "--again" not in sys.argv or n == 39:
                raise
            await asyncio.sleep(0.25)
    print(f"Parachute on http://127.0.0.1:{PORT}  (data in {DATA})", flush=True)
    try:
        await app["stop"].wait()
    finally:
        try:
            await asyncio.wait_for(runner.cleanup(), 15)
        except asyncio.TimeoutError:
            print("Stopped without waiting for everything to close", flush=True)
        if app["again"]:
            subprocess.Popen([sys.executable, "-m", "server.app", "--again"], cwd=ROOT, creationflags=NO_WINDOW)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
