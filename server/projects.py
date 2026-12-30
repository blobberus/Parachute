"""Projects: a folder with instructions, reference files and linked folders, shared by its chats.

A project is an ordinary folder, so it also works from the plain CLI:
  CLAUDE.md         the instructions, which Claude Code loads by itself
  knowledge/        reference files; Claude is told what is there and reads them when needed,
                    so they cost no context until they matter
  .parachute.json   {"name": ..., "folders": [...]}
"""
import base64
import json
import os
import re
from pathlib import Path

HOME = Path(os.environ.get("PARACHUTE_PROJECTS") or Path.home() / "Documents" / "Parachute Projects")
META = ".parachute.json"


def _meta(p):
    try:
        return json.loads((p / META).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def is_project(p):
    return (Path(p) / META).is_file()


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
    return {"path": str(p), "name": m.get("name") or p.name, "folders": m.get("folders", []),
            "instructions": md.read_text("utf-8", "replace") if md.exists() else "", "files": files}


def update(path, b):
    p = check(path)
    m = _meta(p)
    if "instructions" in b:
        (p / "CLAUDE.md").write_text(b["instructions"], "utf-8")
    if "name" in b:
        m["name"] = b["name"].strip()[:100] or p.name
    if "folders" in b:
        bad = [f for f in b["folders"] if not Path(f).is_dir()]
        if bad:
            raise ValueError(f"Folder not found: {bad[0]}")
        m["folders"] = b["folders"][:20]
    if "name" in b or "folders" in b:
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


def session_args(cwd):
    """Launch flags for a chat whose folder is a project."""
    if not is_project(cwd) or Path(cwd).parent != HOME:
        return []
    v, a = view(cwd), []
    for f in v["folders"]:
        if Path(f).is_dir():
            a += ["--add-dir", f]
    if v["files"]:
        names = "\n".join(f"- knowledge/{f['name']} ({f['size'] // 1024 + 1} KB)" for f in v["files"][:200])
        a += ["--append-system-prompt",
              f"This chat belongs to the project \"{v['name']}\". Its reference files are listed here. Read the "
              f"relevant ones before answering something they may cover, and say which you used.\n{names}"]
    return a
