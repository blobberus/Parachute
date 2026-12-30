"""The one tool Parachute gives Claude: open parts of the app when the user asks for them.

It is served over the chat's own stream-json connection (an "sdk" MCP server), so it needs no extra process.
It is always loaded, because Claude does not think to search for it. That costs about 600 tokens a chat.
"""
import asyncio
import re
from pathlib import Path

from . import notify
from .config import THEMES, USER_THEMES
from .files import norm

NAME = "mcp__parachute__window"
CONFIG = {"mcpServers": {"parachute": {"type": "sdk", "name": "parachute"}}}
PATTERNS = "none ripstop twill grid pinstripe scanline dots plus chevron waves scales canopies".split()
OPENS = ["parallel_chat", "new_chat", "git", "file", "terminal", "agents", "projects", "project", "usage", "skills", "settings", "search", "look", "notify"]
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
        "page": {"type": "string", "enum": ["look", "chats", "accounts", "devices"], "description": "settings"},
        "query": {"type": "string", "description": "search"},
        "theme": {"type": "string", "description": "look: theme id, such as tokyo-night"},
        "pattern": {"type": "string", "enum": PATTERNS, "description": "look: background"},
        "accent": {"type": "string", "description": "look: #rrggbb"}}},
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


def call(s, a):
    """Carries out one request from the chat `s` and says what happened."""
    m, row, what = s.m, s.row, a.get("open")
    if what not in OPENS:
        raise ValueError("open must be one of: " + ", ".join(OPENS))
    if what == "look":
        return look(m, a)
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
        return "Sent to the computer" + (f" and {n} phone(s)." if n else ". No phone has notifications on: that is a switch under Devices on the phone.")
    if not m.hub.clients:
        raise ValueError("No Parachute window is open.")
    out = {"open": what, "where": PLACES.get(a.get("place"), "side")}
    path = norm(str(Path(row["cwd"]) / a["path"])) if a.get("path") else Path(row["cwd"])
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
            m.create(path, row["account"], **{k: row[k] for k in ("model", "effort", "mode", "lean")})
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


def reply(s, msg):
    """Answers one MCP message, or None for a notification."""
    k, p = msg.get("method"), msg.get("params") or {}
    if "id" not in msg:
        return {}
    if k == "initialize":
        r = {"protocolVersion": p.get("protocolVersion"), "capabilities": {"tools": {}}, "serverInfo": {"name": "parachute", "version": "1"}}
    elif k == "tools/list":
        r = {"tools": [TOOL]}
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
