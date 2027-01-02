"""The one tool Parachute gives Claude: open parts of the app when the user asks for them.

It is served over the chat's own stream-json connection (an "sdk" MCP server), so it needs no extra process.
It is always loaded, because Claude does not think to search for it. That costs about 700 tokens a chat.
"""
import asyncio
import json
import re
from pathlib import Path

from . import notify, projects, reach, runs
from .config import NAMES, THEMES, USER_THEMES
from .files import norm

NAME = "mcp__parachute__window"
CONFIG = {"mcpServers": {"parachute": {"type": "sdk", "name": "parachute"}}}
PATTERNS = "none ripstop twill grid pinstripe scanline dots plus chevron waves scales canopies".split()
OPENS = ["parallel_chat", "new_chat", "git", "file", "terminal", "agents", "projects", "project", "usage", "skills", "settings", "search", "look", "notify", "switch"]
PLACES = {"beside": "side", "below": "down", "here": "here"}
BRANCHED = ("<note>This is the parallel chat that was just opened, a copy of the conversation so far. The request to open it is "
            "done. Do only what follows.</note>")
MAX_NOTES = 3
MAX_CHATS = 4                                    # new chats one turn may start

TOOL = {
    "name": "window",
    "description": "Controls the Parachute app this chat runs in. Use it whenever the user asks to open or show part of the app: "
                   "a parallel chat (knows this conversation) or new chat (starts empty), the Git workspace, a file, a terminal, "
                   "the agent map, projects, usage, skills, settings, search, or a change of look. Do not use it unasked. "
                   "notify sends the user a notification, on their phone too: when they ask to be pinged, now or once something is done, or for news that matters while they are away. "
                   "switch moves this chat to another provider, account, model or effort, with its history: when: now (once your reply ends) "
                   "or limit (kept ready, for when a usage limit stops this chat). Only when the user asks for it. "
                   # Not about this tool, but the cheapest place to say it: every chat reads this once.
                   "Your replies here render <font size=1 to 7> (3 is normal), LaTeX ($x$, $$x$$), picture files as ![name](path.png), your own HTML pages as ![name](path.html), and "
                   "```graph blocks, a graphing calculator with sliders. One item a line: y = a*sin(b x) | a = 1 [0, 5] (slider) | x^2 + y^2 <= 4 | "
                   "(cos(t), sin(t)) [0, 2pi] | r = 1 + cos(theta) | points: (1, 2) (3, 4) | line: (0, 0) (1, 2) | x: [-5, 5] | title: Waves. End a line with \"text\" to name it.",
    "inputSchema": {"type": "object", "required": ["open"], "properties": {
        "open": {"type": "string", "enum": OPENS},
        "prompt": {"type": "string", "description": "parallel_chat, new_chat: sent as its first message. Leave out to let the user type."},
        "path": {"type": "string", "description": "file, project, or the folder for git, terminal, new_chat. Defaults to this chat's folder."},
        "line": {"type": "integer"},
        "message": {"type": "string", "description": "notify: one short sentence"},
        "place": {"type": "string", "enum": list(PLACES)},
        "page": {"type": "string", "enum": ["look", "chats", "accounts", "devices", "updates"], "description": "settings"},
        "query": {"type": "string", "description": "search"},
        "theme": {"type": "string", "description": "look: theme id, such as tokyo-night"},
        "pattern": {"type": "string", "enum": PATTERNS, "description": "look: background"},
        "accent": {"type": "string", "description": "look: #rrggbb"},
        "provider": {"type": "string", "enum": list(NAMES), "description": "switch"},
        "account": {"type": "string", "description": "switch: its name"},
        "model": {"type": "string", "description": "switch"},
        "effort": {"type": "string", "description": "switch"},
        "when": {"type": "string", "enum": ["now", "limit"], "description": "switch"}}},
    "_meta": {"anthropic/alwaysLoad": True},
}


def look(m, a):
    done = []
    if a.get("theme"):
        ids = sorted({p.stem for d in (THEMES, USER_THEMES) for p in d.glob("*.conf")})
        if a["theme"] not in ids:
            raise ValueError("No such theme. There are: " + ", ".join(ids))
        m.db.set("theme", a["theme"])
        done.append("theme")
    if a.get("pattern"):
        if a["pattern"] not in PATTERNS:
            raise ValueError("No such pattern. There are: " + ", ".join(PATTERNS))
        m.db.set("pattern", {**m.db.get("pattern"), "kind": a["pattern"]})
        done.append("background")
    if a.get("accent"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", a["accent"]):
            raise ValueError("The accent must look like #a97bff.")
        m.db.set("accent", a["accent"])
        done.append("accent")
    if not done:
        raise ValueError("Give a theme, pattern or accent.")
    m.tell_settings()
    return "Changed the " + " and ".join(done) + "."


def switch(s, a):
    """Moves the chat on, at the end of this turn or when a limit stops it."""
    m, row, pr = s.m, s.row, s.m.providers
    p, to, plain = a.get("provider") or row["provider"], {}, lambda x: re.sub(r"[^a-z0-9]", "", str(x).lower())
    if p not in NAMES:
        raise ValueError("provider must be one of: " + ", ".join(NAMES))
    if p != "claude" and not pr.known.get(p, {}).get("ready"):
        raise ValueError(f"{NAMES[p]} is not signed in. The user can do that under Settings, Accounts.")
    if p != row["provider"]:
        to["provider"] = p
    if a.get("account"):
        all_ = m.db.get("accounts") if p == "claude" else pr.logins(p)
        x = next((x for x in all_ if plain(x["name"]) == plain(a["account"])), None)
        if not x:
            raise ValueError(f"No such {NAMES[p]} account. There are: " + ", ".join(x["name"] for x in all_))
        to["account" if p == "claude" else "login"] = x["id"]
    if a.get("model"):
        all_ = m.catalog["models"] if p == "claude" else pr.known[p].get("models") or []
        x = next((x for x in all_ if plain(a["model"]) in (plain(x["value"]), plain(x["displayName"]))), None) or \
            next((x for x in all_ if plain(a["model"]) in plain(x["value"] + x["displayName"])), None)
        if not x:
            raise ValueError("No such model. There are: " + ", ".join(x["value"] for x in all_))
        to["model"] = x["value"]
    if a.get("effort"):
        to["effort"] = str(a["effort"]).lower()
    if not to:
        raise ValueError("Say what to switch to: another provider, account, model or effort.")
    name = " ".join(x for x in (NAMES[p], a.get("account"), a.get("model")) if x)
    if a.get("when") == "limit":
        m.db.update(s.id, fallback=json.dumps(to))
        m.push_session(s.id)
        return f"Ready: when a usage limit stops this chat, it goes on with {name} by itself."
    if s.auto:
        raise ValueError("Claude opened this chat, so only the user can switch it now.")
    s.then = {**to, "go": False}
    m.push_session(s.id)
    return f"This chat switches to {name} as soon as this reply ends. Finish your reply now; the next message is answered there."


def call(s, a):
    """Carries out one request from the chat `s` and says what happened."""
    m, row, what = s.m, s.row, a.get("open")
    if what not in OPENS:
        raise ValueError("open must be one of: " + ", ".join(OPENS))
    if what == "look":
        return look(m, a)
    if what == "switch":
        return switch(s, a)
    if what == "notify":
        text = notify.flat(str(a.get("message") or ""))
        if not text:
            raise ValueError("Give a message.")
        if s.notes >= MAX_NOTES:
            raise ValueError("Enough notifications were sent in this turn.")
        s.notes += 1
        n = m.notifier.tell(s.id, "claude", text)
        if n is False:
            return "Not sent: the user turned off notifications from Claude (Settings, Chats)."
        if n is None:
            return "Shown in Parachute, which the user has open in view. No system notification is sent then, on the phone neither."
        return "Sent to the computer" + (f" and {n} phone(s)." if n else ". No phone has notifications on: that is a switch under Devices on the phone.")
    if not m.hub.clients:
        raise ValueError("No Parachute window is open.")
    out = {"open": what, "where": PLACES.get(a.get("place"), "side")}
    plain = projects.is_plain(row["cwd"]) or (row.get("provider") == "chatgpt" and projects.restricted(row["cwd"]))
    if plain and what == "new_chat" and a.get("path"):       # it could have the files read there instead
        raise ValueError("This chat has no folder, so it cannot start one in a folder. The user can, with New chat. Without a path the new chat has no folder either.")
    here = Path.home() if plain and what in ("git", "terminal") else Path(row["cwd"])       # nobody looks for a terminal in the empty folder
    path = norm(str(here / a["path"])) if a.get("path") else here
    if what == "file":
        if not a.get("path") or not path.is_file():
            raise ValueError(f"File not found: {path}")
        out |= {"path": str(path), "line": a.get("line")}
    elif what in ("git", "terminal", "new_chat", "project"):
        if not path.is_dir():
            raise ValueError(f"Folder not found: {path}")
        out["path"] = str(path)
    elif what == "settings":
        out["page"] = a.get("page") or "chats"
    elif what == "search":
        out["query"] = str(a.get("query") or "")
    if what in ("parallel_chat", "new_chat"):
        if s.auto:                               # or one chat could start another without end
            raise ValueError("Claude opened this chat, so it cannot open more until the user writes in it.")
        if s.opened >= MAX_CHATS:
            raise ValueError(f"{MAX_CHATS} chats were already opened in this turn.")
        s.opened += 1
        new = m.parallel(s.id) if what == "parallel_chat" else \
            m.create(path, row["account"], **{k: row[k] for k in ("provider", "login", "model", "effort", "mode", "lean", "reach") if k in row})
        if what == "parallel_chat":              # its history ends with the request to open it, which is now done
            m.db.update(new["id"], seed=BRANCHED)
            m.db.add_event(new["id"], {"t": "notice", "text": "Claude opened this chat. It is told that with its first message."})
        m.push_session(new["id"])
        out["row"] = m.view(new["id"])
        if a.get("prompt"):
            asyncio.ensure_future(m.get(new["id"]).send(str(a["prompt"]), auto=True))
    m.hub.send(ch="ui", sid=s.id, **out)
    if what in ("parallel_chat", "new_chat"):
        return "Opened it beside this chat" + (" and sent the prompt. Its replies appear there, not here." if a.get("prompt") else ". The user can type in it.")
    return "Opened."


def tools(s):
    """What a chat is given. An agent of a run gets none: it has nobody to show a window to."""
    row = s.row
    if row.get("run"):
        return []
    offer = s.m.db.get("offer_runs", row["account"]) and not projects.is_plain(row["cwd"]) and not projects.restricted(row["cwd"])
    return [TOOL, *([reach.TOOL] if s.reach() != "off" else []), *([runs.TOOL] if offer else [])]


def slow(msg):
    """Whether an answer takes a while, or a click of the user: then `later` gives it."""
    return msg.get("method") == "tools/call" and "id" in msg and (msg.get("params") or {}).get("name") in LATER


LATER = {reach.NAME: reach.run, runs.NAME: runs.suggest}


async def later(s, msg):
    try:
        r = {"content": [{"type": "text", "text": await LATER[msg["params"]["name"]](s, msg["params"].get("arguments") or {})}]}
    except (ValueError, TypeError, KeyError, OSError) as e:
        r = {"content": [{"type": "text", "text": str(e)}], "isError": True}
    return {"jsonrpc": "2.0", "id": msg["id"], "result": r}


def reply(s, msg):
    """Answers one MCP message, or None for a notification."""
    k, p = msg.get("method"), msg.get("params") or {}
    if "id" not in msg:
        return {}
    if k == "initialize":
        r = {"protocolVersion": p.get("protocolVersion"), "capabilities": {"tools": {}}, "serverInfo": {"name": "parachute", "version": "1"}}
    elif k == "tools/list":
        r = {"tools": tools(s)}
    elif k == "tools/call":
        try:
            r = {"content": [{"type": "text", "text": call(s, p.get("arguments") or {})}]}
        except (ValueError, KeyError, OSError) as e:
            r = {"content": [{"type": "text", "text": str(e)}], "isError": True}
    elif k == "ping":
        r = {}
    else:
        return {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Not supported"}}
    return {"jsonrpc": "2.0", "id": msg["id"], "result": r}
