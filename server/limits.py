"""Plan limits for an account, read from the CLI without sending a message, so it costs no tokens."""
import asyncio
import json
import tempfile
import time
from datetime import datetime

from .config import NO_WINDOW, child_env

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


def over(rows):
    """Whether a window has ended since this was read. A program may also answer from what it kept, so an answer can be old too."""
    return any(x["resets"] and x["resets"] <= time.time() for x in rows)


def current(rows):
    """A window whose time is up has started again from nothing."""
    return [{**x, "used": 0, "resets": None} if over([x]) else x for x in rows]


async def ask(claude, account_dir, *what, flags=()):
    """Answers of a short-lived CLI to control requests, by their names. No message is sent."""
    p = await asyncio.create_subprocess_exec(
        claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--tools", "", "--strict-mcp-config", "--no-session-persistence", *flags, cwd=tempfile.gettempdir(),
        env=child_env(account_dir), limit=16 * 1024 * 1024, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, creationflags=NO_WINDOW)
    got = {}
    try:
        p.stdin.write("".join(json.dumps({"type": "control_request", "request_id": s, "request": {"subtype": s}}) + "\n" for s in what).encode())
        await p.stdin.drain()
        async with asyncio.timeout(30):
            async for line in p.stdout:
                m = json.loads(line)
                if m.get("type") != "control_response":
                    continue
                r = m["response"]
                if r["subtype"] != "success":
                    raise RuntimeError(r.get("error", "Claude Code did not answer."))
                got[r["request_id"]] = r["response"]
                if len(got) == len(what):
                    return got
        raise RuntimeError("Claude Code did not answer.")
    finally:
        if p.returncode is None:
            try:
                p.kill()
            except ProcessLookupError:
                pass


async def read(claude, account_dir):
    """Returns (limits, what the CLI said at start: its models and commands)."""
    r = await ask(claude, account_dir, "initialize", "get_usage")
    return tidy(r["get_usage"]), r["initialize"]


class Limits:
    """Keeps each account's limits, shared by every open window.

    A chat whose process is running answers for its account at no cost. Only without one is a process started for it: at most
    every 2 minutes for the account new chats use and every 10 for the others, sooner once a window has ended."""

    def __init__(self, mgr):
        self.mgr, self.seen, self.lock = mgr, {}, asyncio.Lock()
        self.reading, self.told = None, {}                     # the task that reads what is old; what the pages heard last
        self.compacts = {}                                     # (account, model) -> context at which it compacts unless told otherwise

    async def compact_at(self):
        """Tokens at which Claude Code compacts a chat on the default model by itself, 0 when it never does. It is asked once a run."""
        aid = self.mgr.account
        k = aid, self.mgr.db.get("model", aid)
        flags = ("--model", k[1]) if k[1] and k[1] != "default" else ()
        if k not in self.compacts:
            r = (await ask(self.mgr.claude, self.mgr.account_dir(aid), "initialize", "get_context_usage", flags=flags))["get_context_usage"]
            self.compacts[k] = int(r["autoCompactThreshold"]) if r.get("isAutoCompactEnabled") else 0
        return self.compacts[k]

    async def get(self, fresh=False):
        async with self.lock:
            old = lambda a: 10 if fresh or self._chat(a["id"]) else 30 if over(self.seen.get(a["id"], {}).get("limits", [])) else \
                120 if a["id"] == self.mgr.account else 600
            todo = [a for a in self.mgr.db.get("accounts") if time.time() - self.seen.get(a["id"], {}).get("at", 0) > old(a)]
            await asyncio.gather(*(self._read(a) for a in todo), self.mgr.providers.all_limits(fresh, self.tell))
            return self.known()

    def known(self):
        """Every plan as last read, without asking."""
        ids = [a["id"] for a in self.mgr.db.get("accounts")]
        return {**{k: {**v, "limits": current(v["limits"])} for k, v in self.seen.items() if k in ids}, **self.mgr.providers.known_limits()}

    def soon(self):
        if not self.reading or self.reading.done():
            self.reading = asyncio.ensure_future(self.get())
        return self.known()

    def tell(self, k):
        """Each plan reaches the pages as soon as it is read, so a slow one holds up no other."""
        x = self.known().get(k)
        if x and self.told.get(k) != (what := {a: b for a, b in x.items() if a != "at"}):
            self.told[k] = what
            self.mgr.hub.send(ch="limits", accounts={k: x})

    def _chat(self, aid):
        return next((s for s in self.mgr.open.values() if s.proc and s.proc.returncode is None and s.ran_as == aid and s.ran_on == "claude"
                     and s.status != "starting" and not s.stopping), None)

    def _known(self, aid):
        """What was read before and still holds: an answer without limits, or none, does not mean that there are none."""
        return [x for x in self.seen.get(aid, {}).get("limits", []) if (x["resets"] or 0) > time.time()]

    async def _read(self, a):
        await self._one(a)
        self.tell(a["id"])

    async def _one(self, a):
        if s := self._chat(a["id"]):
            try:
                rows = tidy(await s.control("get_usage", timeout=10)) or self._known(a["id"])
                if not over(rows):                             # else it speaks of a window that has ended: a new process knows better
                    self.seen[a["id"]] = {"at": time.time(), "limits": rows}
                    return
            except (RuntimeError, OSError, ValueError, asyncio.TimeoutError):
                pass                                           # it ended just now, or is an older CLI
        try:
            rows, start = await read(self.mgr.claude, a["dir"])
            self.seen[a["id"]] = {"at": time.time(), "limits": rows}
            if a["id"] == "main" and start.get("models"):
                self.mgr.learn(start)
        except (RuntimeError, OSError, ValueError, asyncio.TimeoutError) as e:
            self.seen[a["id"]] = {"at": time.time(), "limits": self._known(a["id"]), "error": str(e) or "Timed out"}
