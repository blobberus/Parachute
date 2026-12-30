"""Conversations started in the terminal or another app, so they can be continued here.

The CLI's transcript format is internal and changes between versions. Everything read from it is
optional: an unreadable line is skipped, and Parachute's own recording never depends on it.
"""
import json
from pathlib import Path

from .sessions import MAX_RESULT, flatten


def _lines(path, limit=None):
    with open(path, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if limit and i >= limit:
                return
            try:
                m = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(m, dict):
                yield m


def _user_text(m):
    c = (m.get("message") or {}).get("content")
    if isinstance(c, list):
        c = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    c = (c or "").strip()
    return "" if m.get("isMeta") or c.startswith("<") else c


def recent(folders, known, limit=60):
    """Newest transcripts across accounts, skipping those Parachute already has."""
    files = []
    for account, folder in folders:
        for p in (folder / "projects").glob("*/*.jsonl"):
            if p.stem not in known:
                files.append((p.stat().st_mtime, account, p))
    out = []
    for mtime, account, p in sorted(files, key=lambda f: -f[0]):
        cwd = title = ""
        for m in _lines(p, 60):
            cwd = cwd or m.get("cwd", "")
            title = m.get("customTitle") or m.get("aiTitle") or title
            if not title and m.get("type") == "user":
                title = _user_text(m)[:80]
        if cwd and title:
            out.append({"id": p.stem, "path": str(p), "cwd": cwd, "title": title.split("\n")[0],
                        "account": account, "updated": mtime})
        if len(out) >= limit:
            break
    return out


def events(path, keep=400):
    """A transcript as Parachute events."""
    out = []
    for m in _lines(Path(path)):
        if m.get("isSidechain"):
            continue
        if m.get("type") == "assistant":
            for b in (m.get("message") or {}).get("content") or []:
                if b.get("type") == "text":
                    out.append({"t": "text", "text": b["text"]})
                elif b.get("type") == "tool_use":
                    out.append({"t": "tool", "id": b["id"], "name": b["name"], "input": b["input"], "parent": None})
        elif m.get("type") == "user":
            if s := _user_text(m):
                out.append({"t": "user", "text": s, "images": 0})
            c = (m.get("message") or {}).get("content")
            for b in c if isinstance(c, list) else []:
                if b.get("type") == "tool_result":
                    s = flatten(b.get("content"))
                    out.append({"t": "done", "id": b["tool_use_id"], "error": bool(b.get("is_error")),
                                "text": s[:MAX_RESULT], "cut": max(0, len(s) - MAX_RESULT), "parent": None})
    return out[-keep:]
