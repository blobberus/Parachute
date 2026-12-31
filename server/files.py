"""File tree, reading, safe writing, search, and signed links for rendered previews."""
import fnmatch
import hashlib
import hmac
import mimetypes
import os
import re
import secrets
import stat
import subprocess
import time
from collections import deque
from pathlib import Path
from urllib.parse import unquote

from .config import NO_WINDOW

SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", "dist", "build",
        ".tox", ".mypy_cache", ".pytest_cache", "target", ".gradle", ".idea", ".taste-skill"}
MAX_TEXT = 5_000_000
MAX_SAVE = 500_000_000            # the largest file another device may download
OPENABLE = {".pptx", ".ppt", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".pdf", ".png", ".jpg", ".jpeg",
            ".gif", ".webp", ".svg", ".html", ".htm", ".txt", ".md", ".mp4", ".mp3", ".wav"}
KINDS = {
    "image": "png jpg jpeg gif webp svg bmp ico avif", "video": "mp4 webm mov m4v",
    "audio": "mp3 wav ogg m4a flac", "pdf": "pdf", "html": "html htm", "markdown": "md markdown mdx",
    "slides": "pptx", "doc": "docx", "sheet": "xlsx xlsm", "table": "csv tsv", "notebook": "ipynb",
}
KIND = {"." + e: k for k, v in KINDS.items() for e in v.split()}
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("font/woff2", ".woff2")

_secret = secrets.token_bytes(32)


def norm(path):
    p = Path(os.path.expandvars(os.path.expanduser(path)))
    if not p.is_absolute():
        raise ValueError("Path must be absolute")
    return Path(os.path.normpath(p))


def tree(path):
    p, out = norm(path), []
    with os.scandir(p) as it:
        for e in it:
            try:
                d = e.is_dir()
                out.append({"name": e.name, "dir": d, "size": 0 if d else e.stat().st_size,
                            "dim": e.name in SKIP or e.name.startswith(".")})
            except OSError:
                continue
    out.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": str(p), "parent": str(p.parent) if p.parent != p else "", "entries": out[:5000]}


def version(p):
    s = p.stat()
    return f"{s.st_mtime_ns}-{s.st_size}"


def read(path):
    p = norm(path)
    st = p.stat()
    if p.is_dir():
        return {"path": str(p), "kind": "folder"}
    r = {"path": str(p), "name": p.name, "size": st.st_size, "version": version(p),
         "kind": KIND.get(p.suffix.lower(), "code"), "raw": raw_url(p), "save": save_url(p) if st.st_size <= MAX_SAVE else ""}
    if r["kind"] in ("code", "markdown", "html", "table", "notebook") or p.suffix.lower() == ".svg":
        if st.st_size > MAX_TEXT:
            return {**r, "kind": "large"}
        b = p.read_bytes()
        if b"\0" in b[:8000] and not b.startswith((b"\xff\xfe", b"\xfe\xff")):
            return {**r, "kind": "binary"}
        for enc in ("utf-8-sig" if b.startswith(b"\xef\xbb\xbf") else "utf-8", "utf-16", "cp1252"):
            if enc == "utf-16" and not b.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            try:
                r["text"], r["encoding"] = b.decode(enc), enc
                break
            except UnicodeDecodeError:
                continue
        else:
            r["text"], r["encoding"] = b.decode("latin-1"), "latin-1"
    return r


def write(path, text, expect=None, encoding="utf-8"):
    """Write atomically; refuse if the file changed since it was read."""
    p = norm(path)
    if p.exists() and expect and version(p) != expect:
        raise FileExistsError("This file changed on disk since you opened it.")
    # The editor sends the file's own line endings back, so bytes are written as given.
    data = text.encode(encoding)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(4)}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return {"version": version(p)}


def walk(root, limit=60000):
    """Project files, honouring .gitignore when the folder is a repository."""
    root = norm(root)
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"],
                       capture_output=True, creationflags=NO_WINDOW)
    if r.returncode == 0:
        yield from [x for x in r.stdout.decode("utf-8", "replace").split("\0") if x][:limit]
        return
    n = 0
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
        for f in names:
            yield os.path.relpath(os.path.join(base, f), root).replace("\\", "/")
            n += 1
            if n >= limit:
                return


# After a path: "#L10", "#L10-L20", ":10", ":10:5", ":10-20", or the heading of a page.
PLACE = re.compile(r"(?:#L(\d+)(?:C\d+)?(?:-L?\d+(?:C\d+)?)?|:(\d+)(?::\d+)?(?:-\d+(?::\d+)?)?|#[^\\/#]*)$", re.I)


def locate(target, base):
    """The file or folder a link in a chat or document means, as {path, dir, line}, or {choices} when several fit.

    Claude writes links in many ways, so the text is tried as it stands before anything is taken off it.
    """
    base, tries = norm(base), []
    for t in dict.fromkeys((target.strip(), unquote(target.strip()))):
        t = re.sub(r"^file:(//(localhost)?(?=/))?/*(?=/|[a-z]:)", "", t, flags=re.I)
        t = re.sub(r"^/+(?=[a-z]:)", "", t, flags=re.I)
        t = re.sub(r"^/([a-z])/", r"\1:/", t, flags=re.I)                    # Git Bash
        tries.append((t, 0))
        if (m := PLACE.search(t)) and m.start():
            tries.append((t[:m.start()], int(m[1] or m[2] or 0)))

    def there(p, line):
        # Opening \\\\server\\share would send this computer's sign-in to a server the text names.
        if str(p).startswith("\\\\") and not str(p).lower().startswith(base.anchor.lower()):
            raise ValueError("Parachute does not open links to other computers on the network.")
        return {"path": str(p.resolve()), "dir": p.is_dir(), "line": line} if p.exists() else None

    for t, line in tries:
        p = Path(os.path.expandvars(os.path.expanduser(t)))
        if hit := there(norm(base / p), line):
            return hit
    for t, line in tries:                                                  # written from a folder above, or from its top
        rel = t.replace("\\", "/").strip("/")
        if "/" in rel and ":" not in rel and ".." not in rel.split("/"):
            for up in (base, *base.parents):
                if hit := there(norm(up / rel), line):
                    return hit
    t, line = tries[-1]
    if name := t.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]:
        rel = "/" + re.sub(r"^(\.*/)+", "", t.replace("\\", "/")).lower()
        found = [f for f in walk(base) if f.lower().endswith("/" + name.lower()) or f.lower() == name.lower()]
        found = [f for f in found if ("/" + f.lower()).endswith(rel)] or found
        if len(found) == 1:
            return there(norm(base / found[0]), line) or {"choices": []}
        if found:
            return {"choices": [{"name": f, "path": str(norm(base / f)), "line": line} for f in sorted(found, key=len)[:12]]}
    raise FileNotFoundError(f"{t}. It may have been moved, renamed or deleted.")


def score(q, s):
    """Subsequence match; higher is better, None is no match."""
    s2, i, pts, last = s.lower(), 0, 0, -2
    for ch in q:
        j = s2.find(ch, i)
        if j < 0:
            return None
        pts += 3 if j == last + 1 else 0
        pts += 2 if j == 0 or s2[j - 1] in "/_-. " else 0
        last, i = j, j + 1
    if q in s2.rsplit("/", 1)[-1]:
        pts += 20
    return pts - len(s) / 50


def find(root, q, limit=60):
    q = q.lower().replace("\\", "/").replace(" ", "")
    hits = [(score(q, f) if q else 0, f) for f in walk(root)]
    hits = sorted((h for h in hits if h[0] is not None), key=lambda h: (-h[0], h[1]))
    return [f for _, f in hits[:limit]]


def names(root, q, dirs=False, limit=80, budget=0.8):
    """Folders (and files, unless dirs) under root whose name matches q, best first.
    Breadth first, so near matches come before deep ones; stops after `budget` seconds."""
    root, q = norm(root), q.lower().replace(" ", "")
    if not q:
        return {"items": [], "done": True}
    end, hits, todo, seen = time.monotonic() + budget, [], deque([(root, "")]), 0
    while todo and time.monotonic() < end and seen < 200000:
        here, rel = todo.popleft()
        try:
            with os.scandir(here) as it:
                for e in it:
                    seen += 1
                    if e.name in SKIP or e.name.startswith("."):
                        continue
                    try:
                        d = e.is_dir(follow_symlinks=False)
                        # Junctions and links can loop or lead far away.
                        if d and (e.is_symlink() or getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                            continue
                    except OSError:
                        continue
                    r = f"{rel}/{e.name}" if rel else e.name
                    if d and rel.count("/") < 10:
                        todo.append((e.path, r))
                    if dirs and not d:
                        continue
                    s = score(q, e.name)
                    if s is not None:
                        hits.append((s + (5 if d else 0) - r.count("/"), r, d))
        except OSError:
            continue
    hits.sort(key=lambda h: (-h[0], h[1].lower()))
    return {"items": [{"path": r, "dir": d} for _, r, d in hits[:limit]], "done": not todo}


def grep(root, q, glob="", limit=300):
    try:
        rx = re.compile(q, re.I)
    except re.error:
        rx = re.compile(re.escape(q), re.I)
    root, out = norm(root), []
    for f in walk(root):
        if glob and not fnmatch.fnmatch(f, glob):
            continue
        p = root / f
        try:
            if p.stat().st_size > 1_000_000:
                continue
            b = p.read_bytes()
        except OSError:
            continue
        if b"\0" in b[:1000]:
            continue
        for n, line in enumerate(b.decode("utf-8", "replace").splitlines(), 1):
            if rx.search(line):
                out.append({"file": f, "line": n, "text": line.strip()[:240]})
                if len(out) >= limit:
                    return out
    return out


# ---- signed links -----------------------------------------------------------
# A preview runs in a sandboxed frame without our cookie, so its link carries a grant for one
# folder instead. Relative links inside an HTML file then resolve with the same grant.
def _sign(folder):
    return hmac.new(_secret, os.path.normcase(folder).encode(), hashlib.sha256).hexdigest()[:40]


def raw_url(p):
    from urllib.parse import quote
    folder = str(p.parent)
    return f"/raw/{_sign(folder)}/{quote(folder.encode().hex())}/{quote(p.name)}"


def save_url(p):
    """A link that downloads this one file and opens nothing else in its folder."""
    folder, name = raw_url(p).split("/")[3:]
    return f"/raw/{_sign('save:' + str(p))}/{folder}/{name}"


def saves(sig, folder_hex, rel):
    return hmac.compare_digest(sig, _sign("save:" + str(Path(bytes.fromhex(folder_hex).decode()) / rel)))


def resolve_raw(sig, folder_hex, rel):
    folder = bytes.fromhex(folder_hex).decode()
    if not hmac.compare_digest(sig, _sign(folder)) and not saves(sig, folder_hex, rel):
        raise PermissionError
    base = Path(folder).resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise FileNotFoundError(rel)
    return p
