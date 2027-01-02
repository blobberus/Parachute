"""Settings, Updates: what is new on GitHub, and bringing this copy up to date.

A Git clone without changes of its own is moved forward here. Any other copy is work for an agent, which follows `.update`:
it can show the user what would be lost and ask. Nothing is fetched until the user presses the button.
"""
import asyncio
import re
import sys
import time
from pathlib import Path

from .config import DATA, ROOT
from .gitops import run

REPO = "https://github.com/blobberus/Parachute.git"
STARTED = time.time()
lock = asyncio.Lock()


def git(*a, cwd=None, ok=(0,)):
    """Without Git's own housekeeping: it may take long, and complains about worktrees it cannot tidy."""
    return run(cwd or ROOT, "git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", *a, ok=ok, timeout=180)


def entries(text):
    """The features in an update log, newest first. Since number 135 each is a version, named before its title."""
    out = []
    for e in re.split(r"^### (?=\d+\. )", text.split("\n## Adding an entry")[0], flags=re.M)[1:]:
        head, _, rest = e.partition("\n")
        m = re.match(r"(\d+)\. (?:(Alpha 0\.\d+): )?(.*?)(?: \(([\d-]+)\))?\s*$", head)
        about = re.split(r"^- (?:Files|Check|Commits?): ", rest, flags=re.M)[0]
        out.append({"n": int(m[1]), "version": m[2] or "", "title": m[3], "date": m[4] or "", "about": " ".join(about.replace("`", "").split())})
    return out


def waits():
    """What has to start again before the code on disk is the code that runs: the window, the server or nothing."""
    newer = lambda files: any(f.stat().st_mtime > STARTED for f in files if f.exists())
    return "window" if newer([ROOT / "desktop.py", ROOT / "webpane.py"]) else "server" if newer((ROOT / "server").glob("*.py")) else ""


def newest():
    """The version of the code on disk, such as Alpha 0.1. Empty for a copy from before there were versions."""
    log = ROOT / ".update"
    m = re.search(r"^### \d+\. (?:(Alpha 0\.\d+): )?", log.read_text("utf-8"), re.M) if log.exists() else None      # the first is the newest
    return m and m[1] or ""


running = newest()


def version():
    """The version that runs: after an update the old one, until what has to start again has done so."""
    global running
    if not waits():
        running = newest()
    return running


async def check():
    """Asks GitHub. `why` is empty when `install` can do it, otherwise what makes it a job for an agent."""
    log = ROOT / ".update"
    have = max((e["n"] for e in entries(log.read_text("utf-8"))), default=0) if log.exists() else 0
    if (ROOT / ".git").exists():
        await git("fetch", "--quiet", "origin", "+refs/heads/main:refs/remotes/origin/main")
        new = (await git("rev-parse", "origin/main")).strip()
        behind = int(await git("rev-list", "--count", f"HEAD..{new}"))
        text = await git("show", f"{new}:.update")
        branch = (await git("symbolic-ref", "--short", "-q", "HEAD", ok=(0, 1))).strip()
        why = ("" if not behind else "branch" if branch != "main" else
               "changed" if (await git("status", "--porcelain", "--untracked-files=no")).strip() else
               "commits" if int(await git("rev-list", "--count", f"{new}..HEAD")) else "")
    else:                                                       # from the ZIP: its version is the last number in its log
        bare = DATA / "update.git"
        if not bare.exists():
            await git("init", "--quiet", "--bare", str(bare), cwd=DATA)
        await git("fetch", "--quiet", "--depth", "1", REPO, "+refs/heads/main:refs/heads/main", cwd=bare)
        new = (await git("rev-parse", "main", cwd=bare)).strip()
        text = await git("show", "main:.update", cwd=bare)
        behind = sum(e["n"] > have for e in entries(text))
        why = "zip" if behind else ""
    return {"have": have, "version": newest(), "to": new, "behind": behind, "new": [e for e in entries(text) if e["n"] > have] if behind else [],
            "why": why, "waits": waits(), "agent": {"cwd": str(ROOT), "text": brief(why)}}


WHY = {"branch": "It is a Git clone on another branch than main.", "changed": "It is a Git clone with changes that are not committed.",
       "commits": "It is a Git clone with commits that are not on GitHub.", "zip": "It was installed from the ZIP, so it has no Git history."}


def brief(why):
    return (f"Bring this copy of Parachute, in {ROOT}, up to date with {REPO}. {WHY.get(why, '')}\n\n"
            "Read `.update` as it is in that repository now, not the one here, and follow its part \"Update a copy\". Before anything "
            "of mine would be lost or changed (edits, commits, files I added), show me what it is and ask. Do not stop or restart "
            "Parachute: you are running inside it, and other chats may be working. Tell me at the end whether I have to restart it "
            "or close it and open it again.")


async def install(to):
    """Moves a clean clone forward to `to`, the version the user was shown."""
    if lock.locked():
        raise ValueError("An update is already running.")
    async with lock:
        now = await check()
        if now["why"]:
            raise ValueError(WHY[now["why"]] + " An agent can update it.")
        if not re.fullmatch("[0-9a-f]{40}", to):
            raise ValueError("Check for updates first.")
        await git("merge-base", "--is-ancestor", to, now["to"])    # only what is on GitHub's main
        need = (await git("show", f"{to}:requirements.txt")).replace("\r\n", "\n")
        if need != (ROOT / "requirements.txt").read_text("utf-8"):   # first, so that a failure leaves the old code with what it needs
            f = DATA / "update-requirements.txt"
            f.write_text(need, "utf-8")
            try:
                await run(ROOT, str(Path(sys.executable).with_name("python.exe")), "-m", "pip", "install", "--quiet",
                          "--disable-pip-version-check", "-r", str(f), timeout=900)
            finally:
                f.unlink(missing_ok=True)
        await git("merge", "--ff-only", "--quiet", to)
        return {"waits": waits()}
