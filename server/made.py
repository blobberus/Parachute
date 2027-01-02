"""The files a chat made, for download on another device.

A computer that may only look at chats gets these and nothing else, so the rule is narrow: what Claude wrote with its file
tools, and what it names in a reply, if that lies in the chat's folder and changed since the chat began (a report that a
command produced). Hidden files, keys among them, are never offered."""
import re
from pathlib import Path

from . import files

WROTE = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
NAMED = re.compile(r"`([^`\n]{3,260})`|\]\(<?([^()<>\n]{3,260}?)>?\)")
MOST = 200


def hidden(parts):
    return any(x.startswith(".") or x.lower() in ("appdata", "node_modules", "__pycache__") for x in parts)


def names(text):
    """What a reply may mean as a file: code and link targets, without a line number after them."""
    for m in NAMED.finditer(text):
        t = (m[1] or m[2]).strip()
        if "." in t and not re.match(r"[a-z][\w+.-]+:", t, re.I):
            yield t
            if (p := files.PLACE.search(t)) and p.start():
                yield t[:p.start()]


def listing(events, cwd, since):
    """[{name, path, size, time, save}], newest first. `save` is a link to that one file, empty if it is too big."""
    cwd = files.norm(cwd)
    home, failed, found = cwd.resolve(), {e["id"] for e in events if e["t"] == "done" and e.get("error")}, {}
    since -= .01                                                          # a file written within one tick of the clock can look older
    asked = set()                                                         # a long chat names the same files again and again

    def take(target, wrote):
        if (target, wrote) in asked:
            return
        asked.add((target, wrote))
        try:
            p = files.norm(str(cwd / target))
            if str(p).startswith("\\\\") and not str(p).lower().startswith(cwd.anchor.lower()):
                return                                                    # asking for it would sign in to that computer
            p = p.resolve()
            if p in found or not p.is_file():
                return
            st = p.stat()
        except (OSError, ValueError):
            return
        if wrote:
            if p.name.startswith(".") or {".claude", ".git", ".ssh"} & set(p.parts):
                return
        elif not p.is_relative_to(home) or hidden(p.relative_to(home).parts) or st.st_mtime < since:
            return
        found[p] = {"name": p.name, "path": str(p), "size": st.st_size, "time": st.st_mtime,
                    "save": files.save_url(p) if st.st_size <= files.MAX_SAVE else ""}
    for e in events:
        if e["t"] == "tool" and e.get("name") in WROTE and e["id"] not in failed:
            if t := (e.get("input") or {}).get(WROTE[e["name"]]):
                take(str(t), True)
        elif e["t"] == "text":
            for t in names(e.get("text") or ""):
                take(t, False)
    return sorted(found.values(), key=lambda f: -f["time"])[:MOST]


def of(db, sid, target=""):
    """The files of one chat. With `target`, only what a link with that text means."""
    row = db.one("select cwd, created from sessions where id=?", sid)
    if not row:
        raise KeyError(sid)
    out = listing(db.events(sid, 0, 10 ** 6, ("tool", "done", "text")), row["cwd"], row["created"])
    if target:
        want = set()
        for t in {target, *names(f"`{target}`")}:
            try:
                want.add(str(files.norm(str(files.norm(row["cwd"]) / t)).resolve()).lower())
            except (OSError, ValueError):
                pass
        out = [f for f in out if f["path"].lower() in want] or [f for f in out if f["name"].lower() == target.replace("\\", "/").rsplit("/", 1)[-1].lower()]
    return out
