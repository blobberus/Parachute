"""Git and GitHub, through the user's own `git` and `gh`."""
import asyncio
import json
import os

from .config import NO_WINDOW


async def run(cwd, *argv, ok=(0,), stdin=None, timeout=90):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"}
    p = await asyncio.create_subprocess_exec(
        *argv, cwd=cwd, env=env, creationflags=NO_WINDOW, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL)
    try:
        out, err = await asyncio.wait_for(p.communicate(stdin.encode() if stdin is not None else None), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise RuntimeError(f"{argv[0]} {argv[1]} timed out")
    if p.returncode not in ok:
        raise RuntimeError((err or out).decode("utf-8", "replace").strip()[-800:] or f"{argv[0]} failed")
    return out.decode("utf-8", "replace")


async def status(cwd):
    try:
        top = (await run(cwd, "git", "rev-parse", "--show-toplevel")).strip()
    except (RuntimeError, OSError):
        return {"repo": False}
    raw, branches, log = await asyncio.gather(                 # at once: starting Git is most of what each costs
        run(cwd, "git", "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all"),
        run(cwd, "git", "branch", "--format=%(refname:short)"),
        run(cwd, "git", "log", "-30", "--format=%h%x1f%s%x1f%ar%x1f%an", ok=(0, 128)))
    r = {"repo": True, "root": os.path.normpath(top), "branch": "", "upstream": "", "ahead": 0, "behind": 0,
         "files": []}
    parts = iter(raw.split("\0"))
    for s in parts:
        if s.startswith("# branch.head "):
            r["branch"] = s[14:]
        elif s.startswith("# branch.upstream "):
            r["upstream"] = s[18:]
        elif s.startswith("# branch.ab "):
            a, b = s[12:].split()
            r["ahead"], r["behind"] = int(a), -int(b)
        elif s[:2] in ("1 ", "2 "):
            f = s.split(" ", 8 if s[0] == "1" else 9)
            r["files"].append({"path": f[-1], "x": f[1][0], "y": f[1][1]})
            if s[0] == "2":
                next(parts, None)
        elif s.startswith("u "):
            r["files"].append({"path": s.split(" ", 10)[-1], "x": "U", "y": "U"})
        elif s.startswith("? "):
            r["files"].append({"path": s[2:], "x": ".", "y": "?"})
    r["files"] = r["files"][:2000]
    r["branches"] = branches.split("\n")[:-1][:200]
    r["log"] = [dict(zip(("hash", "subject", "when", "who"), x.split("\x1f"))) for x in log.splitlines()]
    return r


async def diff(cwd, path="", staged=False, untracked=False, commit=""):
    if commit:
        return await run(cwd, "git", "show", "--stat", "--patch", "--format=%h %s%n%an, %ar%n", commit, "--")
    if untracked:
        return await run(cwd, "git", "diff", "--no-index", "--", os.devnull, path, ok=(0, 1))
    return await run(cwd, "git", "diff", *(["--cached"] if staged else []), "--", *([path] if path else []))


async def act(cwd, action, paths=(), message="", branch=""):
    root = (await run(cwd, "git", "rev-parse", "--show-toplevel")).strip()
    paths = list(paths)
    if action == "stage":
        await run(root, "git", "add", "-A", "--", *paths)
    elif action == "unstage":
        await run(root, "git", "reset", "-q", "--", *paths)
    elif action == "commit":
        if not message.strip():
            raise ValueError("Write a commit message first.")
        await run(root, "git", "commit", "-F", "-", stdin=message)
    elif action == "push":
        await run(root, "git", "push", "-u", "origin", "HEAD", timeout=300)
    elif action == "pull":
        await run(root, "git", "pull", "--ff-only", timeout=300)
    elif action in ("switch", "create"):
        await run(root, "git", "check-ref-format", "--branch", branch)
        await run(root, "git", "switch", *(["-c"] if action == "create" else []), branch)
    else:
        raise ValueError(f"Unknown action {action}")


# ---- GitHub -----------------------------------------------------------------
async def gh_json(cwd, *a):
    return json.loads(await run(cwd, "gh", *a))


async def github(cwd):
    prs, issues = await asyncio.gather(
        gh_json(cwd, "pr", "list", "--limit", "30", "--json",
                "number,title,author,headRefName,isDraft,reviewDecision,updatedAt,url"),
        gh_json(cwd, "issue", "list", "--limit", "30", "--json", "number,title,author,labels,updatedAt,url"),
        return_exceptions=True)
    if isinstance(prs, Exception):
        raise prs
    return {"prs": prs, "issues": [] if isinstance(issues, Exception) else issues}


async def pr(cwd, n):
    info, d = await asyncio.gather(
        gh_json(cwd, "pr", "view", str(int(n)), "--json",
                "number,title,body,author,state,isDraft,headRefName,baseRefName,additions,deletions,"
                "changedFiles,reviewDecision,statusCheckRollup,comments,url"),
        run(cwd, "gh", "pr", "diff", str(int(n))))
    return {**info, "diff": d[:400_000]}


async def issue(cwd, n):
    return await gh_json(cwd, "issue", "view", str(int(n)), "--json",
                         "number,title,body,author,state,labels,comments,url")


async def create_pr(cwd, title, body, draft):
    await run(cwd, "git", "push", "-u", "origin", "HEAD", timeout=300)
    out = await run(cwd, "gh", "pr", "create", "--title", title, "--body-file", "-",
                    *(["--draft"] if draft else []), stdin=body, timeout=120)
    return out.strip().splitlines()[-1]


async def comment(cwd, kind, n, body):
    if kind not in ("pr", "issue") or not body.strip():
        raise ValueError("Nothing to post.")
    await run(cwd, "gh", kind, "comment", str(int(n)), "--body-file", "-", stdin=body)
