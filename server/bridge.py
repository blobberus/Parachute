"""Makes another provider's program look like a running `claude`.

A chat (`Session`) starts one process, writes stream-json lines to it and reads stream-json lines back. A Bridge has the same
few members (stdin, stdout, stderr, wait, kill, returncode) and translates in between, so queueing, requests for permission,
stopping, usage and autocontinue work for every provider with the code they already have. `codex.py` speaks to ChatGPT's
program, `acp.py` to Google's.
"""
import asyncio
import json
import os
import re
import shlex
import uuid

from . import rates
from .config import NO_WINDOW, child_env

WRAPPED = re.compile(r'''^"?[^"]*?(powershell|pwsh|bash|sh|cmd)(?:\.exe)?"?\s+(?:-\w+\s+)*?(?:-Command|-lc|-c|/c)\s+(['"]?)(.*)\2$''', re.S | re.I)


def command(line):
    """(tool name, what was typed) of a command as a provider reports it, without the shell it is wrapped in."""
    m = WRAPPED.match(line or "")
    if not m:
        return "Bash", line or ""
    return "PowerShell" if m[1].lower() in ("powershell", "pwsh") else "Bash", m[3].replace("''", "'") if m[2] == "'" else m[3]


LOOK = set("get-content gc cat type get-childitem gci ls dir get-item gi select-string sls select-object select measure-object measure sort-object test-path get-location pwd rg git".split())
GIT = {"diff", "log", "show", "status", "blame", "grep", "ls-files"}
RUNS = {"git": ("--output", "--output-directory", "--ext-diff", "--textconv", "--open-files-in-pager"), "rg": ("--pre", "--pre-glob", "--hostname-bin")}       # options that write a file or start a program
SHELL = re.compile(r'([a-z]:\\(windows|program files)\\.*\\)?(powershell|pwsh)(\.exe)?', re.I)
TYPED = re.compile(r"""(?P<space>[ \t]+)|(?P<next>[;|]|\r?\n)|'(?P<one>(?:[^'\r\n]|'')*)'|"(?P<two>[^"`$\r\n]*)"|(?P<bare>[^\s;|'"`$(){}<>&@%^#]+)""")


def looks(line, cwd):
    """Whether a command as a provider reports it only reads files within `cwd`. What is not clearly that is not."""
    try:
        shell, *flags, run, text = shlex.split(line or "")       # Codex joins the words the way a Unix shell would read them
    except ValueError:
        return False
    if not SHELL.fullmatch(shell) or ".." in shell or run.lower() != "-command" or {f.lower() for f in flags} - {"-noprofile", "-nologo", "-noninteractive"} or re.search(r'[\u2018-\u201f\u2028\u2029\x85\xa0]', text):       # PowerShell takes curly quotes for quotes
        return False
    steps, at, glued = [[]], 0, False
    while at < len(text):
        m = TYPED.match(text, at)
        if not m:
            return False
        at, kind = m.end(), m.lastgroup
        if kind == "next":
            steps.append([])
        elif kind != "space":
            word = m[kind].replace("''", "'") if kind == "one" else m[kind]
            steps[-1][-1:] = [steps[-1][-1] + word] if glued else [*steps[-1][-1:], word]
        glued = kind not in ("next", "space")
    return any(steps) and all(_looks(s, cwd) for s in steps if s)


def _looks(words, cwd):
    what, args = words[0].lower(), words[1:]
    if what not in LOOK or what == "git" and (not args or args[0] not in GIT):
        return False
    for before, w in zip(words, args):
        if w.startswith("-"):
            flag = w.split("=")[0]
            if any(bad.startswith(flag) for bad in RUNS.get(what, ()) if len(flag) > 2) or what == "git" and not w.startswith("--") and "O" in w:
                return False
            if what in ("gc", "cat", "type", "get-content") and w.lower().startswith("-w"):       # -Wait never ends
                return False
            if "=" not in w and ":" not in w:
                continue
            w = re.split("[=:]", w, maxsplit=1)[1]
        elif before.lower() == "-pattern":
            continue
        for p in w.split(","):
            if p.startswith("~") or ".." in re.split(r"[\\/]", p) or what not in ("git", "rg") and re.match(r"\w{2,}:", p):       # env:, HKLM: and the like
                return False
            if (re.match(r"[A-Za-z]:|[\\/]", p) or p.startswith(":")) and not under(p, cwd):
                return False
    return True


def under(p, cwd):
    p, root = (os.path.normcase(os.path.abspath(x)) for x in (p, cwd))
    return p == root or p.startswith(root.rstrip("\\/") + os.sep)


def edit(diff):
    """(old, new) text of a unified diff, for the same view as Claude's edits."""
    old, new = [], []
    for line in diff.splitlines():
        if line.startswith(("@@", "---", "+++", "\\")):
            if line.startswith("@@") and old + new:
                old.append("…"), new.append("…")
            continue
        if not line.startswith("+"):
            old.append(line[1:])
        if not line.startswith("-"):
            new.append(line[1:])
    return "\n".join(old), "\n".join(new)


class _In:
    def __init__(self, take):
        self.take, self.closed = take, False

    def write(self, data):
        for line in data.decode().splitlines():
            self.take(json.loads(line))

    async def drain(self):
        await asyncio.sleep(0)

    def close(self):
        self.closed = True
        self.take(None)


class _Lines:
    """What the chat reads: lines put in by the bridge, until None."""

    def __init__(self):
        self.q = asyncio.Queue()

    def __aiter__(self):
        return self

    async def __anext__(self):
        x = await self.q.get()
        if x is None:
            raise StopAsyncIteration
        return x


class Bridge:
    """What both providers share. A subclass has `open` (after the program started), `prompt`, `steer`, `interrupt`, `told`
    (a notification), `asked` (a request to us) and `answer` (what the user said to it)."""

    argv = ()

    def __init__(self, o):
        self.o = o                              # model, effort, mode, cwd, lean, thread, rules, skills, folders, tools, login ...
        self.model, self.effort, self.mode = o["model"], o["effort"], o["mode"]
        self.stdin, self.stdout, self.stderr = _In(self.take), _Lines(), _Lines()
        self.returncode, self.p = None, None
        self.waits, self.n = {}, 0              # our requests to the program
        self.asks = {}                          # its requests, shown to the user: our id -> (its id, what kind, its params)
        self.items = {}                         # steps by id
        self.jobs = set()
        self.ended = asyncio.Event()
        self.active = False                     # a turn runs
        self.pending = ""                       # goes in front of the next message
        self.usage, self.kept = {}, {}          # tokens of this turn by model; and those of a plan it goes on from

    # ---- the program ----
    async def spawn(self):
        self.p = await asyncio.create_subprocess_exec(
            *self.o["argv"], cwd=self.o["cwd"], env={**child_env(), **self.o.get("env", {})}, limit=64 * 1024 * 1024,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, creationflags=NO_WINDOW)
        self.job(self.read())
        self.job(self.read_err())
        return self

    def job(self, co):
        t = asyncio.ensure_future(co)
        self.jobs.add(t)
        t.add_done_callback(self.jobs.discard)
        return t

    async def read_err(self):
        async for line in self.p.stderr:
            if b"ERROR" in line or b"rror:" in line:
                self.stderr.q.put_nowait(re.sub(rb"\x1b\[[0-9;]*m", b"", line))

    async def read(self):
        try:
            async for line in self.p.stdout:
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                try:
                    if "method" not in m:
                        f = self.waits.pop(m.get("id"), None)
                        if f and not f.done():
                            f.set_exception(RuntimeError(self.trouble(m["error"]))) if m.get("error") else f.set_result(m.get("result") or {})
                    elif "id" in m:
                        self.asked(m["id"], m["method"], m.get("params") or {})
                    else:
                        self.told(m["method"], m.get("params") or {})
                except Exception as e:                      # one odd message must not end a chat
                    self.stderr.q.put_nowait(f"Parachute could not read a message: {e!r}".encode())
        finally:
            await self.p.wait()
            for f in self.waits.values():
                if not f.done():
                    f.set_exception(ConnectionError("The program ended"))
            self.returncode = self.p.returncode or 0
            self.stderr.q.put_nowait(None)
            self.stdout.q.put_nowait(None)
            self.ended.set()

    def trouble(self, e):
        return str(e.get("message") or e)

    def put(self, o):
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", **o}, ensure_ascii=False) + "\n").encode())

    async def call(self, method, params=None, timeout=60):
        self.n += 1
        f = self.waits[self.n] = asyncio.get_running_loop().create_future()
        i = self.n
        self.put({"id": i, "method": method, "params": params if params is not None else {}})
        try:
            return await (asyncio.wait_for(f, timeout) if timeout else f)
        finally:
            self.waits.pop(i, None)

    async def wait(self):
        await self.ended.wait()
        return self.returncode

    def kill(self):
        try:
            self.p.kill()
        except ProcessLookupError:
            pass

    # ---- from the chat ----
    def take(self, m):
        if m is None:
            self.p.stdin.close()                # both programs end with their input
        elif m["type"] == "user":
            self.job(self.said(m["message"]["content"]))
        elif m["type"] == "control_response":
            r = m["response"]
            if k := self.asks.pop(r["request_id"], None):
                self.answer(*k, r.get("response") or {"behavior": "deny", "message": r.get("error", "")})
        elif m["type"] == "control_request":
            self.job(self.control(m["request_id"], m["request"]))

    async def said(self, content):
        parts = content if isinstance(content, list) else [{"type": "text", "text": content}]
        text = "\n\n".join(p["text"] for p in parts if p["type"] == "text")
        pics = [p["source"] for p in parts if p["type"] == "image"]
        try:
            if self.active and await self.steer(text, pics):
                return
            before, self.pending = self.pending, ""
            await self.prompt(before + text, pics)
        except Exception as e:
            self.finish(error=str(e) or repr(e))

    async def control(self, rid, r):
        try:
            out = await self.do(r["subtype"], r)
            res = {"subtype": "success", "request_id": rid, "response": out or {}}
        except Exception as e:
            res = {"subtype": "error", "request_id": rid, "error": str(e) or repr(e)}
        self.out({"type": "control_response", "response": res})

    async def do(self, k, r):
        if k == "initialize":
            return await self.open()
        if k == "interrupt":
            return await self.interrupt()
        if k == "set_model":
            self.model = r["model"]
        elif k == "set_permission_mode":
            self.mode = "manual" if r["mode"] == "default" else r["mode"]
        elif k == "apply_flag_settings":
            self.effort = r["settings"].get("effortLevel") or self.effort
        elif k == "get_context_usage":
            u = getattr(self, "last", {})
            return {"totalTokens": u.get("context", 0), "maxTokens": u.get("window", 0),
                    "categories": [{"name": "Conversation, instructions and tools", "tokens": u.get("context", 0), "kind": "used"}]}
        else:
            return await self.more(k, r)
        await self.changed(k)

    async def changed(self, k):
        pass

    async def more(self, k, r):
        raise RuntimeError(f"{self.name} has no such thing in Parachute.")

    # ---- to the chat ----
    def out(self, o):
        self.stdout.q.put_nowait(json.dumps(o, ensure_ascii=False).encode())

    def begin(self):
        self.active, self.usage, self.kept = True, self.kept, {}
        self.out({"type": "system", "subtype": "init"})

    def text(self, s, parent=None, kind="text"):
        if s.strip():
            self.out({"type": "assistant", "parent_tool_use_id": parent,
                      "message": {"content": [{"type": kind, "text" if kind == "text" else "thinking": s}]}})

    def tool(self, i, name, inp, parent=None):
        self.out({"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}})

    def done(self, i, text="", error=False, parent=None, pics=()):
        content = text if not pics else [{"type": "text", "text": text}, *pics]
        self.out({"type": "user", "parent_tool_use_id": parent,
                  "message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": error, "content": content}]}})

    def start_live(self, kind):
        self.out({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": kind}}})

    def live(self, s, kind="text"):
        self.out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"text" if kind == "text" else "thinking": s}}})

    def ask(self, its, kind, params, tool, inp, reason="", always=None, agent="", later=False):
        rid = uuid.uuid4().hex
        self.asks[rid] = (its, kind, params)
        self.out({"type": "control_request", "request_id": rid, "request": {
            "subtype": "can_use_tool", "tool_name": tool, "input": inp, "decision_reason": reason, "agent_id": agent,
            "permission_suggestions": always or [], **({"later": True} if later else {})}})

    def own(self, its, name, args):
        """A tool of Parachute itself, answered by the chat."""
        rid = uuid.uuid4().hex
        self.asks[rid] = (its, "window", {})
        self.out({"type": "control_request", "request_id": rid, "request": {
            "subtype": "mcp_message", "server_name": "parachute",
            "message": {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}}})

    def drop_asks(self):
        """The program no longer waits for these."""
        for rid in list(self.asks):
            _, kind, _ = self.asks.pop(rid)
            if kind != "async_questions":
                self.out({"type": "control_cancel_request", "request_id": rid})

    def spent(self, model, fresh, read, write, output, window=0):
        u = self.usage.setdefault(model, {"inputTokens": 0, "outputTokens": 0, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0, "costUSD": 0})
        for k, v in (("inputTokens", fresh), ("cacheReadInputTokens", read), ("cacheCreationInputTokens", write), ("outputTokens", output)):
            u[k] += max(0, v or 0)
        u["costUSD"] = rates.cost(model, u["inputTokens"], u["cacheReadInputTokens"], u["cacheCreationInputTokens"], u["outputTokens"])
        if window:
            u["contextWindow"] = window

    def finish(self, error="", ms=0, limited=None):
        """Ends the turn. `limited` is when a plan limit that ended it lifts, 0 when that is not known."""
        self.active = False
        self.drop_asks()
        if limited is not None:
            self.out({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": limited}})
        self.out({"type": "result", "is_error": bool(error), "result": error, "duration_ms": ms or 0, "limited": limited is not None,
                  "model_usage_since_last_result": self.usage})
        self.usage = {}
