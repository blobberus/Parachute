"""Skills for Parachute sessions, kept in one private plugin folder.

Every session gets that folder with --plugin-dir, so an installed skill works with every account
and nothing in ~/.claude is changed. Turning a skill off moves it aside: its description then
costs no context.
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import NO_WINDOW, ROOT, SKILL_PLUGIN

ON, OFF = SKILL_PLUGIN / "skills", SKILL_PLUGIN / "off"
SCRIPTS = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".ps1", ".cmd", ".bat", ".exe", ".dll"}


def ensure():
    ON.mkdir(parents=True, exist_ok=True)
    OFF.mkdir(exist_ok=True)
    f = SKILL_PLUGIN / ".claude-plugin" / "plugin.json"
    f.parent.mkdir(exist_ok=True)
    if not f.exists():
        f.write_text(json.dumps({"name": "parachute", "version": "1.0.0",
                                 "description": "Skills installed in Parachute"}))


def catalog():
    return json.loads((ROOT / "server" / "catalog.json").read_text("utf-8"))


def front(md):
    """name and description from SKILL.md front matter, including folded values."""
    m = re.match(r"---\s*\n(.*?)\n---", md, re.S)
    out, key = {}, None
    for line in (m.group(1) if m else "").splitlines():
        if k := re.match(r"([\w-]+):\s*(.*)", line):
            key = k[1]
            out[key] = "" if k[2] in (">", "|", ">-", "|-") else k[2].strip().strip("\"'")
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def installed():
    ensure()
    out = []
    for base, on in ((ON, True), (OFF, False)):
        for d in sorted(base.iterdir()):
            f = d / "SKILL.md"
            if f.exists():
                md = front(f.read_text("utf-8", "replace"))
                src = d / ".source"
                out.append({"id": d.name, "name": md.get("name", d.name), "description": md.get("description", ""),
                            "on": on, "path": str(f), "source": src.read_text("utf-8") if src.exists() else "",
                            "scripts": sum(1 for x in d.rglob("*") if x.suffix.lower() in SCRIPTS),
                            "tokens": (len(md.get("description", "")) + len(d.name)) // 4 + 10})
    return out


def _git(*args):
    r = subprocess.run(["git", "-c", "core.symlinks=false", *args],
                       capture_output=True, text=True, timeout=180, creationflags=NO_WINDOW)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:] or "Could not download that repository.")
    return r.stdout.strip()


def _clone(repo, into, pattern):
    """Download only the files matching `pattern`: skill repositories often carry large media."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("Use owner/repo.")
    _git("clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
         f"https://github.com/{repo}.git", str(into))
    _git("-C", str(into), "sparse-checkout", "set", "--no-cone", pattern)
    _git("-C", str(into), "checkout", "-q")


def parse(source):
    """Accepts owner/repo, owner/repo@skill, or a GitHub link to a repo or folder."""
    s = source.strip().rstrip("/")
    if m := re.match(r"https?://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?(?:/tree/[^/]+/(.+))?$", s):
        return m[1], m[2] or ""
    repo, _, name = s.partition("@")
    return repo, name


def look(source):
    """Skills in a repository, without installing any."""
    repo, want = parse(source)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        _clone(repo, Path(t) / "r", "SKILL.md")
        return [{"path": p, **{k: v for k, v in f.items() if k in ("name", "description")}}
                for p, f in _found(Path(t) / "r", want)]


def _found(root, want=""):
    seen = {}
    for f in sorted(root.rglob("SKILL.md"), key=lambda f: len(f.parts)):
        rel = f.parent.relative_to(root).as_posix()
        if any(x.startswith(".") and x != ".claude" or x in ("tests", "node_modules") for x in rel.split("/")
               if x != "."):
            continue
        md = front(f.read_text("utf-8", "replace"))
        name = md.get("name") or f.parent.name
        if want and want not in (name, rel, f.parent.name):
            continue
        seen.setdefault(name, (rel, md))
    return list(seen.values())


def install(repo, path):
    """Copy one skill folder. Nothing from it is run."""
    ensure()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        root = Path(t) / "r"
        _clone(repo, root, "/*" if path in ("", ".") else f"/{path}/")
        src = (root / path).resolve()
        if not src.is_relative_to(root.resolve()) or not (src / "SKILL.md").is_file():
            raise ValueError("No skill at that path.")
        name = front((src / "SKILL.md").read_text("utf-8", "replace")).get("name") or src.name
        name = re.sub(r"[^\w-]+", "-", name).strip("-") or "skill"
        dst = ON / name
        for old in (dst, OFF / name):
            if old.exists():
                shutil.rmtree(old)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "node_modules"))
        commit = _git("-C", str(root), "rev-parse", "--short", "HEAD")
        (dst / ".source").write_text(f"{repo}/{path} at {commit}", "utf-8")
    return name


def _one(name):
    for base in (ON, OFF):
        d = base / name
        if d.parent == base and (d / "SKILL.md").exists():
            return d
    raise ValueError("That skill is not installed.")


def toggle(name, on):
    d = _one(name)
    dst = (ON if on else OFF) / name
    if d != dst:
        shutil.move(d, dst)


def remove(name):
    shutil.rmtree(_one(name))
