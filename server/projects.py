"""Projects: a folder with instructions, reference files and linked folders, shared by its chats.

A project is an ordinary folder, so it also works from the plain CLI:
  CLAUDE.md         the instructions, which Claude Code loads by itself
  knowledge/        reference files; Claude is told what is there and reads them when needed,
                    so they cost no context until they matter
  .parachute.json   {"name": ..., "only": bool, "folders": [{"path": ..., "access": "edit" | "read"}],
                     "start": {"provider", "login", "model", "effort"}}, what its new chats use instead of the settings

`limit` enforces the folder access. It runs before every file tool, whatever the permission mode.
"""
import base64
import json
import os
import re
import tempfile
from pathlib import Path

from .config import PLAIN

HOME = Path(os.environ.get("PARACHUTE_PROJECTS") or Path.home() / "Documents" / "Parachute Projects")
META = ".parachute.json"
WRITES = {"Edit", "MultiEdit", "Write", "NotebookEdit"}
PLAIN_RULES = ("This is an ordinary chat, without a folder. You cannot run commands or see, search or change files on the user's computer; the working folder is "
               "empty and means nothing to the user, so do not mention it. You can read the files the user attaches here. If something needs their files, say "
               "that they can attach them, or start a chat in a folder.")
LIMITED = "Read|Edit|MultiEdit|Write|NotebookEdit|Glob|Grep|LSP|Bash|PowerShell|Monitor"


def _meta(p):
    try:
        return json.loads((p / META).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _folders(m):
    """Linked folders. Earlier versions stored plain paths, which could be edited."""
    return [{"path": f, "access": "edit"} if isinstance(f, str) else f for f in m.get("folders", [])]


def start(cwd):
    """What new chats in this folder start with, where its project has an exception from the settings."""
    return _meta(Path(cwd)).get("start") or {}


def is_project(p):
    return (Path(p) / META).is_file()


def restricted(cwd):
    if Path(cwd).parent != HOME or not is_project(cwd):
        return False
    v = view(cwd)
    return v["only"] or any(f["access"] == "read" for f in v["folders"])


def is_plain(p):
    """A chat without a folder. It runs in an empty one of Parachute's own, and where it runs is all that marks it."""
    return os.path.normcase(str(p)) == os.path.normcase(str(PLAIN))


def listing():
    if not HOME.is_dir():
        return []
    out = [{"path": str(d), "name": _meta(d).get("name") or d.name} for d in HOME.iterdir() if is_project(d)]
    return sorted(out, key=lambda x: x["name"].lower())


def _safe(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(" .")
    if not name or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        raise ValueError("Choose another name.")
    return name[:100]


def create(name):
    d = HOME / _safe(name)
    if d.exists():
        raise FileExistsError(f"A project called {name} already exists.")
    (d / "knowledge").mkdir(parents=True)
    (d / META).write_text(json.dumps({"name": name.strip()[:100], "folders": []}, ensure_ascii=False, indent=1), "utf-8")
    (d / "CLAUDE.md").write_text("", "utf-8")
    return view(d)


def check(path):
    p = Path(path)
    if p.parent != HOME or not is_project(p):
        raise ValueError("Not a Parachute project.")
    return p


def view(path):
    p = check(path)
    m, md, k = _meta(p), p / "CLAUDE.md", p / "knowledge"
    files = [{"name": f.name, "size": f.stat().st_size, "path": str(f)}
             for f in sorted(k.iterdir()) if f.is_file()] if k.is_dir() else []
    return {"path": str(p), "name": m.get("name") or p.name, "folders": _folders(m), "only": bool(m.get("only")), "start": m.get("start") or {},
            "instructions": md.read_text("utf-8", "replace") if md.exists() else "", "files": files}


def update(path, b):
    p = check(path)
    m = _meta(p)
    if "instructions" in b:
        (p / "CLAUDE.md").write_text(b["instructions"], "utf-8")
    if "name" in b:
        m["name"] = b["name"].strip()[:100] or p.name
    if "folders" in b:
        new = [{"path": f["path"], "access": "read" if f.get("access") == "read" else "edit"} for f in _folders(b)]
        had = {f["path"] for f in _folders(m)}
        bad = [f["path"] for f in new if f["path"] not in had and not Path(f["path"]).is_dir()]
        if bad:
            raise ValueError(f"Folder not found: {bad[0]}")
        m["folders"] = new[:20]
    if "only" in b:
        m["only"] = bool(b["only"])
    if "start" in b:
        m["start"] = {k: str(v)[:80] for k, v in (b["start"] or {}).items() if k in ("provider", "login", "model", "effort") and v}
    if {"name", "folders", "only", "start"} & set(b):
        (p / META).write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
    return view(p)


def add_file(path, name, data):
    p = check(path) / "knowledge"
    p.mkdir(exist_ok=True)
    name = _safe(Path(name).name)
    dst, n = p / name, 2
    while dst.exists():
        dst, n = p / f"{Path(name).stem} {n}{Path(name).suffix}", n + 1
    dst.write_bytes(base64.b64decode(data))


def session_args(cwd, rules=""):
    """Launch flags for a chat: `rules` for every chat, and what its project adds. One flag, as the CLI takes only the last."""
    if is_plain(cwd):
        rules = "\n\n".join(x for x in (rules, PLAIN_RULES) if x)
    if not is_project(cwd) or Path(cwd).parent != HOME:
        return ["--append-system-prompt", rules] if rules else []
    v, a, say = view(cwd), [], []
    for f in v["folders"]:
        if Path(f["path"]).is_dir():
            a += ["--add-dir", f["path"]]
    if v["folders"]:
        say.append("Its linked folders:\n" + "\n".join(f"- {f['path']} ({'read only' if f['access'] == 'read' else 'can edit'})" for f in v["folders"]))
    if v["only"]:
        say.append("The user limited this project to its own folder and those linked. Do not work around that.")
    if v["files"]:
        names = "\n".join(f"- knowledge/{f['name']} ({f['size'] // 1024 + 1} KB)" for f in v["files"][:200])
        say.append("Its reference files are listed here. Read the relevant ones before answering something they may "
                   f"cover, and say which you used.\n{names}")
    text = [rules, f"This chat belongs to the project \"{v['name']}\". " + "\n".join(say) if say else ""]
    if any(text):
        a += ["--append-system-prompt", "\n\n".join(t for t in text if t)]
    return a


def _real(cwd, p):
    p = re.sub(r"^/([a-zA-Z])/", r"\1:/", str(p))                  # Git Bash style
    return os.path.normcase(os.path.realpath(os.path.join(cwd, os.path.expanduser(p))))


def _within(p, root):
    return p == root or p.startswith(root.rstrip("\\/") + os.sep)


def _targets(tool, i, cwd):
    """The places a file tool would touch."""
    out = [_real(cwd, i[k]) for k in ("file_path", "notebook_path", "path", "filePath") if i.get(k)]
    pat = i.get("pattern") if tool == "Glob" else i.get("glob") if tool == "Grep" else ""
    if pat:                                                       # a pattern can point elsewhere by itself
        out.append(_real(os.path.join(cwd, i.get("path") or ""), re.split(r"[*?\[{]", pat)[0] or "."))
    return out or [_real(cwd, ".")]


def plain_limit(hook, own=()):
    """The same for a chat without a folder, or ("allow", why): it reads what the user attached (`own`) and its own long results, nothing else."""
    tool, i = str(hook.get("tool_name")), hook.get("tool_input") or {}
    if tool.startswith("mcp__"):                                  # a connector works on a server, other tools may run on this computer
        return None if tool.startswith(("mcp__claude_ai_", "mcp__parachute__")) else ("deny", "This chat has no folder, so tools that run on this computer are off in it.")
    p = str(i.get("file_path") or "")
    if tool == "Read" and p and not p.startswith(("\\\\", "//")):       # asking for a network path would sign in to that computer
        t = hook.get("transcript_path")
        roots = [_real(PLAIN, r) for r in (*own, *([os.path.splitext(t)[0]] if t else []))]
        if any(_within(_real(PLAIN, p), r) for r in roots):
            return "allow", "The user attached it."                # so asking once more would be for nothing
    return "deny", "This chat has no folder: it can only read files the user attaches to it."


def limit(project, hook, own=()):
    """None, or ("deny" | "ask", why) for a tool call in a project's chat. `own` are folders Claude Code itself needs."""
    m = _meta(Path(project))
    only, folders = bool(m.get("only")), _folders(m)
    if not only and not any(f["access"] == "read" for f in folders):
        return None
    tool, i, cwd = hook.get("tool_name"), hook.get("tool_input") or {}, hook.get("cwd") or project
    if tool in ("Bash", "PowerShell", "Monitor"):
        return "ask", "This project limits folder access, and a command can reach any folder. Check it first."
    roots = [(_real(project, "."), "edit"), *((_real(project, f["path"]), f["access"]) for f in folders), *((_real(project, r), "read") for r in own)]
    if hook.get("transcript_path"):                               # Claude Code's notes and long results for this project
        t = os.path.dirname(hook["transcript_path"])
        roots += [(_real(project, t), "read"), (_real(project, os.path.join(t, "memory")), "edit")]
    roots.sort(key=lambda r: -len(r[0]))                          # the closest folder decides
    scratch = _real(project, os.path.join(tempfile.gettempdir(), "claude"))
    for p in _targets(tool, i, cwd):
        if tool in WRITES and os.path.basename(p).split(":")[0] == META:
            return "deny", "Only the user can change this project's folder access."
        if _within(p, scratch) and str(hook.get("session_id")).lower() in p.split(os.sep):
            continue
        access = next((a for r, a in roots if _within(p, r)), None)
        if access is None and only:
            return "deny", "Outside the folders this project may use. The user can link the folder on the project page."
        if access == "read" and tool in WRITES:
            return "deny", "This folder is read only in this project. The user can change that on the project page."
    return None
