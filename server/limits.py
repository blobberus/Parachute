"""Plan limits for an account, read from the CLI without sending a message, so it costs no tokens."""
import asyncio
import json
import tempfile
import time
from datetime import datetime

from .config import NO_WINDOW, child_env

ASK = [{"type": "control_request", "request_id": n, "request": {"subtype": s}}
       for n, s in (("init", "initialize"), ("usage", "get_usage"))]


def tidy(r):
    """[{name, used 0-100, resets epoch}] from a get_usage answer, five-hour limit first."""
    out = []
    for x in (r.get("rate_limits") or {}).get("limits") or []:
        scope = x.get("scope") or {}
        what = next((v["display_name"] for v in scope.values() if isinstance(v, dict) and v.get("display_name")), "")
        if x.get("percent") is None or (what and not x["percent"]):
            continue                                           # an unused side limit is noise
        name = "5-hour" if x.get("group") == "session" else "Weekly" if x.get("group") == "weekly" else x["kind"].replace("_", " ")
        at = x.get("resets_at")
        out.append({"name": f"{name}, {what}" if what else name, "used": x["percent"],
                    "resets": datetime.fromisoformat(at).timestamp() if at else None})
    return out


async def read(claude, account_dir):
    """Returns (limits, what the CLI said at start: its models and commands)."""
    p = await asyncio.create_subprocess_exec(
        claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--tools", "", "--strict-mcp-config", "--no-session-persistence", cwd=tempfile.gettempdir(),
        env=child_env(account_dir), limit=16 * 1024 * 1024, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, creationflags=NO_WINDOW)
    start = {}
    try:
        p.stdin.write("".join(json.dumps(a) + "\n" for a in ASK).encode())
        await p.stdin.drain()
        async with asyncio.timeout(30):
            async for line in p.stdout:
                m = json.loads(line)
                if m.get("type") != "control_response":
                    continue
                r = m["response"]
                if r["subtype"] != "success":
                    raise RuntimeError(r.get("error", "Claude Code did not report plan limits."))
                if r["request_id"] == "init":
                    start = r["response"]
                else:
                    return tidy(r["response"]), start
        raise RuntimeError("Claude Code did not report plan limits.")
    finally:
        if p.returncode is None:
            try:
                p.kill()
            except ProcessLookupError:
                pass


class Limits:
    """Keeps each account's limits for a minute; shared by every open window."""

    def __init__(self, mgr):
        self.mgr, self.seen, self.lock = mgr, {}, asyncio.Lock()

    async def get(self, fresh=False):
        async with self.lock:
            old = 10 if fresh else 60
            todo = [a for a in self.mgr.db.get("accounts") if time.time() - self.seen.get(a["id"], {}).get("at", 0) > old]
            await asyncio.gather(*(self._one(a) for a in todo))
            ids = [a["id"] for a in self.mgr.db.get("accounts")]
            return {k: v for k, v in self.seen.items() if k in ids}

    async def _one(self, a):
        try:
            rows, start = await read(self.mgr.claude, a["dir"])
            self.seen[a["id"]] = {"at": time.time(), "limits": rows}
            if a["id"] == "main" and start.get("models"):
                self.mgr.learn(start)
        except (RuntimeError, OSError, ValueError, asyncio.TimeoutError) as e:
            self.seen[a["id"]] = {"at": time.time(), "limits": [], "error": str(e) or "Timed out"}
