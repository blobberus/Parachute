"""Private copies of a folder, so that agents can build and try things without touching the user's files.

The folder as it is now, with what is not committed yet, becomes one commit that no branch points to. Each agent gets a Git
worktree of it in DATA/runs/<run>/. The user's index, branch and files stay as they are. A folder without Git gets a
repository of its own beside the copies, so nothing is written to it either. Files that Git ignores are not copied.

`g` is what has to be remembered of all this: {home, root, rel, base, private}.
"""
import asyncio
import os
import shutil
import stat
import subprocess
from pathlib import Path

from .config import NO_WINDOW, RUNS, child_env

SKIP = ("node_modules", ".venv", "venv", "__pycache__", ".next", ".cache")
MOST_FILES, MOST_BYTES = 20_000, 300_000_000         # of a folder without Git
SHOWN = 400_000                                      # characters of a diff
ME = ("-c", "user.name=Parachute", "-c", "user.email=parachute@localhost")


async def git(cwd, *argv, index=None, ok=(0,), timeout=300):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    p = await asyncio.create_subprocess_exec("git", "-c", "core.longpaths=true", "-c", "core.quotepath=false", *argv, cwd=str(cwd), env=env, creationflags=NO_WINDOW,
                                             stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise RuntimeError("Git took too long.") from None
    if p.returncode not in ok:
        raise RuntimeError((err or out).decode("utf-8", "replace").strip()[-600:] or "Git failed")
    return out.decode("utf-8", "replace")


def main(g):
    """What makes Git look at the user's folder."""
    return ("--git-dir", str(Path(g["home"]) / "repo.git"), "--work-tree", g["root"]) if g["private"] else ()


async def top(folder):
    """The root of the repository a folder is in, or ""."""
    try:
        return os.path.normpath((await git(folder, "rev-parse", "--show-toplevel")).strip())
    except (RuntimeError, OSError):
        return ""


def weigh(folder):
    """Refuses a folder too big to copy, such as a home folder."""
    n = size = 0
    for d, dirs, names in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for f in names:
            n += 1
            try:
                size += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
        if n > MOST_FILES or size > MOST_BYTES:
            raise ValueError("This folder is not a Git repository and too big to copy for each agent. Choose a smaller folder, or run git init in it.")


async def start(home, folder):
    home, folder = Path(home), os.path.normpath(str(folder))
    home.mkdir(parents=True, exist_ok=True)
    root = await top(folder)
    g = {"home": str(home), "root": root or folder, "rel": os.path.relpath(folder, root) if root else ".", "base": "", "private": not root}
    if g["private"]:
        await asyncio.to_thread(weigh, folder)
        await git(home, "init", "-q", "--bare", "repo.git")
        await git(home / "repo.git", "config", "core.autocrlf", "false")
        (home / "repo.git" / "info").mkdir(exist_ok=True)
        (home / "repo.git" / "info" / "exclude").write_text("\n".join(x + "/" for x in SKIP), "utf-8")
    try:
        head = (await git(g["root"], *main(g), "rev-parse", "--verify", "-q", "HEAD^{commit}")).strip()
    except RuntimeError:
        head = ""                                    # nothing was committed yet
    g["base"] = await snapshot(g, g["root"], head, "base", main(g))
    return g


# What running something leaves behind, where .gitignore does not say so. A version is not made of it.
JUNK = [f":(exclude,glob)**/{x}/**" for x in ("__pycache__", "node_modules", ".pytest_cache", ".mypy_cache", ".ruff_cache")]


async def snapshot(g, where, parent, name, flags=()):
    """A commit of everything in `where` as it is now, or `parent` when that is the same. Uses an index of its own."""
    index = Path(g["home"]) / f"index-{name}"
    index.unlink(missing_ok=True)
    try:
        was = Path(where) / (await git(where, *flags, "rev-parse", "--git-path", "index")).strip()
        if was.is_file():
            shutil.copy2(was, index)                 # so that only what changed is read
        await git(where, *flags, "-c", "core.safecrlf=false", "-c", "advice.addEmbeddedRepo=false", "add", "-A", "--", ".", *JUNK, index=index)
        tree = (await git(where, *flags, "write-tree", index=index)).strip()
    finally:
        index.unlink(missing_ok=True)
    if parent and (await git(where, *flags, "rev-parse", parent + "^{tree}")).strip() == tree:
        return parent
    return (await git(where, *flags, *ME, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"Parachute: {name}")).strip()


async def add(g, name):
    """A copy called `name`. Returns the folder in it that matches the one the user works in."""
    at = Path(g["home"]) / name
    if not at.exists():
        quiet = Path(g["home"]) / "no-hooks"
        quiet.mkdir(exist_ok=True)
        await git(g["root"], *main(g), "-c", f"core.hooksPath={quiet}", "worktree", "add", "-q", "--detach", str(at), g["base"])
    here = at / g["rel"]
    here.mkdir(parents=True, exist_ok=True)          # an empty folder is not in Git
    return os.path.normpath(str(here))


async def harvest(g, name):
    """What was changed in a copy: {commit, files: [{path, add, del}]}. The patch is kept beside the copies."""
    at = Path(g["home"]) / name
    commit = await snapshot(g, at, g["base"], name)
    files = []
    if commit != g["base"]:
        for line in (await git(at, "diff", "--numstat", "--no-renames", "-z", g["base"], commit)).split("\0"):
            if line:
                a, d, path = line.split("\t", 2)
                files.append({"path": path, "add": int(a) if a != "-" else 0, "del": int(d) if d != "-" else 0})
    await git(at, "diff", "--binary", "--full-index", "--no-color", "--no-ext-diff", f"--output={Path(g['home']) / (name + '.patch')}", g["base"], commit)
    return {"commit": commit, "files": files}


async def diff(g, commit, most=SHOWN):
    out = await git(g["root"], *main(g), "diff", "--no-color", "--no-ext-diff", g["base"], commit)
    return out if len(out) <= most else out[:most] + f"\n[{len(out) - most} more characters]"


async def apply(g, name):
    """Puts the changes of a copy into the user's folder, all or nothing. They stay uncommitted."""
    patch = Path(g["home"]) / f"{name}.patch"
    if not patch.is_file():
        raise ValueError("That version has no changes.")
    try:
        await git(g["root"], *main(g), "apply", "--check", "--whitespace=nowarn", str(patch))
    except RuntimeError as e:
        raise ValueError("Your files changed since the run began, so this version no longer fits on top of them. Nothing was changed. "
                         f"{'' if g['private'] else 'Keep it as a branch instead and merge that. '}Git says: {e}") from e
    await git(g["root"], *main(g), "apply", "--whitespace=nowarn", str(patch))


async def branch(g, name, commit):
    if g["private"]:
        raise ValueError("This folder has no Git repository, so there is nowhere for a branch.")
    await git(g["root"], "check-ref-format", "--branch", name)
    await git(g["root"], "branch", name, commit)
    return name


async def check(command, cwd, timeout=600):
    """Runs a command the user approved: {ok, code, out}. The end of a long output is kept, as that is where results are."""
    p = await asyncio.create_subprocess_shell(command, cwd=cwd, env=child_env(), creationflags=NO_WINDOW, stdin=asyncio.subprocess.DEVNULL,
                                              stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out = (await asyncio.wait_for(p.communicate(), timeout))[0]
        return {"ok": p.returncode == 0, "code": p.returncode, "out": out.decode("utf-8", "replace")[-8000:]}
    except asyncio.TimeoutError:
        return {"ok": False, "code": None, "out": f"Stopped after {timeout // 60} minutes."}
    finally:
        if p.returncode is None:                     # with everything it started
            await asyncio.to_thread(subprocess.run, ["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)


def _free(fn, path, _):
    os.chmod(path, stat.S_IWRITE)                    # Git marks its objects read only
    fn(path)


async def drop(home, g=None):
    """Removes the copies. Not with `git worktree remove`: that can follow a link out of the copy and empty what it finds."""
    home = Path(home)
    if home.parent != RUNS or not home.is_dir():
        return
    await asyncio.to_thread(shutil.rmtree, home, onerror=_free)
    if g and not g["private"] and Path(g["root"]).is_dir():
        await git(g["root"], "worktree", "prune")
