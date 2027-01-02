"""One long-lived `claude` process per open session, spoken to over stream-json.

Facts this relies on (checked against CLI 2.1.358):
- `--permission-prompt-tool stdio` turns permission prompts into can_use_tool control requests.
- initialize, interrupt, set_model, set_permission_mode, apply_flag_settings (effortLevel),
  get_context_usage and side_question are control requests that work mid-session.
- result.model_usage_since_last_result holds that turn's own usage; total_cost_usd is cumulative.
"""
import asyncio
import contextlib
import json
import re
import secrets
import shutil
import time
import uuid
from pathlib import Path

from . import images as pictures
from . import projects, providers, reach, recall, runs, saving, window
from .notify import Notifier, asking, flat
from .config import FORKS, KEPT, LEAN_TOOLS, NO_WINDOW, PLAIN_TOOLS, PORT, SKILL_PLUGIN, UPLOADS, child_env

MAX_RESULT = 20_000          # characters of a tool result worth recording
MODES = ("manual", "acceptEdits", "plan", "auto")


def flatten(content):
    """Tool result content as plain text."""
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        out.append(c.get("text", "") if c.get("type") == "text" else f"[{c.get('type')}]")
    return "\n".join(out)


def snapshot(path, new):
    """Copy a transcript as it is now, so the original can move on before the copy is first used."""
    dst = FORKS / new / Path(path).name
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = Path(path).read_bytes()
    dst.write_bytes(data[:data.rfind(b"\n") + 1])                 # drop a line still being written
    return str(dst)


CONTINUE = "Continue from where you left off."
# What is known of a chat's context, kept for each provider it was with and put back when it returns.
CONTEXT = ("context", "window", "called", "cached", "cache_ttl", "cache_model", "compacted")
# What /clear sets aside and /recover puts back.
KEEP = (*CONTEXT, "started", "claude_id", "resume_path", "fork_from", "seed", "lanes", "provider", "login", "model", "effort",
        "summary", "summary_at", "summary_for")
RECHECK = 900                    # seconds until another try when no reset time is known


def titled(text):
    """The title a chat gets from its first message."""
    return re.sub(r"\s+", " ", re.sub(r"```.*?```", "", text, flags=re.S)).strip()[:60]


def discard(paths):
    """To the Recycle Bin. A file something still holds stays, and the CLI removes it when it expires."""
    from send2trash import send2trash
    for p in paths:
        with contextlib.suppress(Exception):
            send2trash(str(p))


def transcripts(row):
    """Every transcript a chat may still go on from: its own, the one since /clear, and the one set aside."""
    return {row["id"], row["claude_id"], json.loads(row["cleared"] or "{}").get("claude_id")} - {"", None}


def clock(t):
    return time.strftime("%H:%M" if t - time.time() < 72000 else "%a %H:%M", time.localtime(t))


def seed(passage, source, thread):
    """What a chat opened from a highlight is told with its first message."""
    if not passage:
        return ""
    out = [f'<reference from="{source[:80]}">\n{passage[:40000]}\n</reference>']
    if thread:
        out += ["Side discussion about that passage so far:"]
        out += [f"<question>\n{x['q'][:8000]}\n</question>\n<answer>\n{x['a'][:20000]}\n</answer>" for x in thread[-12:]]
    return "\n\n".join(out)


def choice_question(text):
    """Text-only replies can end with a question and a short list of choices."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    options = []
    while lines and len(options) < 6:
        match = re.fullmatch(r"(?:[-*+]|[1-6A-Fa-f][.)])\s+(.{1,200})", lines[-1])
        if not match:
            break
        options.append({"label": match[1], "description": ""})
        lines.pop()
    if len(options) >= 2 and lines and lines[-1].rstrip("*_").endswith(("?", "\uff1f")) and text.count("```") % 2 == 0:
        return {"question": lines[-1], "options": options[::-1]}


class Session:
    def __init__(self, mgr, row):
        self.m, self.id = mgr, row["id"]
        self.proc = None
        self.ran_as = ""                # the account that process is signed in with
        self.ran_on = "claude"          # and who answers there: its lane, see providers.py
        self.then = None                # a switch asked for while it works, made when the turn ends
        self.sent = None                # the newest message, until something answers it
        self.reader = None
        self.status = "idle"            # idle | starting | working | waiting
        self.turn = False               # the chat itself is working; its background agents may outlast that
        self.ran_reach = False          # and whether it was given the tool in reach.py
        self.perms = {}                 # request id -> request shown to the user
        self.consents = {}              # those of Parachute itself: request id -> future
        self.agents = {}                # task id -> running subagent
        self.waiters = {}               # control request id -> future
        self.live = {}                  # content being streamed, for windows that join late
        self.out_live = 0
        self.last = time.time()
        self.lock = asyncio.Lock()
        self.errors = []
        self.stopping = False
        self.halted = False             # the user stopped this turn, so its end is no news
        self.notes = 0                  # notifications Claude sent in this turn
        self.said = ""                  # its last words, for the notification that it is done
        self.limit = None               # when a plan limit that refuses requests ends, as the CLI last reported
        self.opened = 0                 # chats Claude opened in this turn
        self.calls = 0                  # model calls of the chat itself in this turn
        self.agent_calls = {}           # message id -> tokens it stored, for the calls of its agents
        self.stored = 0                 # tokens the chat's own calls stored in this turn
        self.rebuilt = []               # what had to be stored again: {cause, tokens}
        self.squeezed = None            # the row before a compaction in this turn
        self.booked = {}                # usage of this process booked outside a turn, which the next result counts again
        self.offered = False            # Claude suggested a run since the user last wrote
        self.auto = False               # its newest prompt was sent by Claude from another chat

    @property
    def row(self):
        return self.m.db.one("select * from sessions where id=?", self.id)

    # ---- outbound -------------------------------------------------------
    def record(self, **ev):
        ev["seq"] = self.m.db.add_event(self.id, ev)
        ev["ts"] = time.time()
        self.m.hub.send(ch="session", sid=self.id, ev=ev)
        return ev["seq"]

    def set_status(self, s):
        if s != self.status:
            self.status = s
            self.m.hub.send(ch="status", sid=self.id, status=s, output=self.out_live)

    def settle(self):
        """The status that follows from what is open: a request, the chat's own turn, or neither."""
        self.set_status("waiting" if self.perms else "working" if self.turn else "idle")

    def write(self, obj):
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())

    async def control(self, subtype, timeout=30, **req):
        rid = uuid.uuid4().hex
        fut = self.waiters[rid] = asyncio.get_running_loop().create_future()
        self.write({"type": "control_request", "request_id": rid,
                    "request": {"subtype": subtype, **req}})
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self.waiters.pop(rid, None)

    # ---- providers ------------------------------------------------------
    @staticmethod
    def lanes(row):
        return json.loads(row["lanes"] or "{}")

    def lane(self, k, **f):
        """Changes what is kept of one provider in this chat. None takes a key out."""
        all_ = self.lanes(self.row)
        all_[k] = {a: b for a, b in {**all_.get(k, {}), **f}.items() if b is not None}
        self.m.db.update(self.id, lanes=json.dumps(all_))

    def reach(self, row=None):
        """off, ask or auto. The setting rules over the chat: turned off there, it is off everywhere at once."""
        row = row or self.row
        v = row.get("reach")
        return v if v in ("ask", "auto") and self.m.db.get("reach", row["account"]) != "off" else "off"

    def rules(self, row):
        return saving.RULES if self.m.db.get("save_tokens", row["account"]) else ""

    def recall(self, after):
        """The conversation after an event, for a provider that was not there. Not the message being sent."""
        now = self.sent["seq"] if self.sent else 10 ** 12
        return recall.text([e for e in self.m.db.events(self.id, limit=10 ** 6) if after < e["seq"] < now], self.id, not after)

    def mend(self):
        """Claude cannot resume what it has no transcript of, so it begins one and is told the conversation, like a provider new to the chat."""
        if not (self.proc and self.proc.returncode is None and self.ran_on == "claude" and not self.stopping) and self.m.lost(self.row):
            self.lane("claude", new=1, seq=None)
            self.m.db.update(self.id, context=0, called=0, cached=0, compacted=0)
        return self.row

    def missed(self, row):
        """What the provider that answers now has to be told first, or ""."""
        if row["provider"] == "local":
            return ""  # LocalChat rebuilds the dialogue on every request.
        k = providers.lane(row)
        here = self.lanes(row).get(k)
        if here is None:
            return "" if k == "claude" else self.recall(0)       # Claude without a record: a chat from before there were providers
        return self.recall(here["seq"]) if "seq" in here else self.recall(0) if here.get("new") else ""

    # ---- process --------------------------------------------------------
    def argv(self, row):
        a = [self.m.claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
             "--verbose", "--include-partial-messages", "--forward-subagent-text", "--permission-prompt-tool", "stdio",
             "--mcp-config", json.dumps(window.CONFIG), "--allowedTools", window.NAME if self.reach(row) == "off" else f"{window.NAME},{reach.FULL}",
             "--permission-mode", row["mode"] if row["mode"] in MODES else "manual"]
        if row["model"] and row["model"] != "default":
            a += ["--model", row["model"]]
        if row["effort"]:
            a += ["--effort", row["effort"]]
        if projects.is_plain(row["cwd"]):                # it cannot write, so instructions for keeping a memory would be 700 tokens for nothing
            a += ["--tools", PLAIN_TOOLS, "--settings", '{"autoMemoryEnabled": false}']
        elif row["run"]:
            a += self.m.runs.argv(row)
        elif row["lean"]:
            a += ["--tools", LEAN_TOOLS]
        if (SKILL_PLUGIN / ".claude-plugin" / "plugin.json").exists():
            a += ["--plugin-dir", str(SKILL_PLUGIN)]
        get = lambda k: self.m.db.get(k, row["account"])
        a += projects.session_args(row["cwd"], self.rules(row))
        if (n := get("autocompact")) + saving.COMPACT_ROOM >= 100_000:       # the least the CLI takes
            a += ["--autocompact", str(int(n) + saving.COMPACT_ROOM)]
        if row["started"] and not self.lanes(row).get("claude", {}).get("new"):
            # A transcript path works across accounts; an id only within one config folder.
            path = self.m.transcript(row)
            a += ["--resume", str(path) if path else row["claude_id"] or self.id, "--allow-account-switch"]
        elif row["fork_from"] and Path(row["fork_from"]).exists():
            a += ["--resume", row["fork_from"], "--fork-session", "--session-id", row["claude_id"] or self.id, "--allow-account-switch"]
        else:
            a += ["--session-id", row["claude_id"] or self.id]
        return a

    async def start(self):
        async with self.lock:
            row = self.row
            lane = providers.lane(row)
            if self.proc and self.proc.returncode is None and self.stopping:
                await self.reader                   # on its way out: a message now needs a new one
            if self.proc and self.proc.returncode is None:
                # After a switch of account or of web reach the running process keeps the old one until its work is done.
                same = self.ran_on == lane and (self.ran_as == row["account"] or lane != "claude") and self.ran_reach == (self.reach(row) != "off")
                if same or self.status != "idle" or self.agents:
                    return
                await self.stop()
                await self.reader               # its last words must not land on the new process
            if not Path(row["cwd"]).is_dir():
                raise ValueError(f"Folder not found: {row['cwd']}")
            row = self.mend()
            self.set_status("starting")
            self.stopping, self.errors, self.booked = False, [], {}
            self.calls, self.stored, self.agent_calls, self.rebuilt, self.squeezed = 0, 0, {}, [], None
            try:
                self.proc = await self.m.providers.spawn(self, row) if lane != "claude" else await asyncio.create_subprocess_exec(
                    *self.argv(row), cwd=row["cwd"], env=child_env(self.m.account_dir(row["account"])),
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, limit=64 * 1024 * 1024, creationflags=NO_WINDOW)
            except BaseException:
                self.set_status("idle")
                raise
            self.ran_as, self.ran_on, self.ran_reach = row["account"], lane, self.reach(row) != "off"
            self.reader = asyncio.ensure_future(self.read(self.proc))
            asyncio.ensure_future(self.read_err(self.proc))
            try:
                plain = projects.is_plain(row["cwd"])
                hooks = {"hooks": {"PreToolUse": [{"matcher": projects.LIMITED + "|mcp__.*" * plain, "hookCallbackIds": ["folders"]}]}} \
                    if plain or row["run"] or projects.is_project(row["cwd"]) else {}
                info = await self.control("initialize", timeout=60, sdkMcpServers=["parachute"], **hooks)
            except (asyncio.TimeoutError, ConnectionError, *([RuntimeError] if lane != "claude" else [])) as e:
                self.set_status("idle")
                raise RuntimeError(self.why() or str(e) or f"{providers.NAMES[row['provider']]} did not start") from e
            if lane == "claude":
                self.m.learn(info)

    async def wake(self):
        """Has the process running without a turn. True if it had to be started."""
        if self.proc and self.proc.returncode is None and not self.stopping:
            return False
        waiting = len(self.m.queue.get(self.id, ()))
        await self.start()
        if self.status == "starting":
            if len(self.m.queue.get(self.id, ())) > waiting:         # written meanwhile, and nothing else would send it
                self.next()
            self.settle()
        return True

    def why(self):
        return "\n".join(self.errors[-6:]).strip()

    async def read_err(self, proc):
        async for line in proc.stderr:
            self.errors = (self.errors + [line.decode("utf-8", "replace").rstrip()])[-30:]

    async def read(self, proc):
        try:
            async for line in proc.stdout:
                try:
                    self.handle(json.loads(line))
                except json.JSONDecodeError:
                    continue
                except Exception as e:                      # one odd message must not end a session
                    self.record(t="notice", level="error", text=f"Parachute could not read a message: {e!r}")
        finally:
            await proc.wait()
            for f in self.waiters.values():
                if not f.done():
                    f.set_exception(ConnectionError("Claude exited"))
            if self.proc is proc:
                was, self.turn = self.status, False
                self.clear_perms()
                self.live = {}
                self.agents = {}                             # they lived in that process
                await asyncio.sleep(0.05)
                if was in ("working", "waiting", "starting") and not self.stopping:
                    self.record(t="notice", level="error",
                                text=self.why() or f"{providers.NAMES[self.ran_on.split(':')[0]]} exited (code {proc.returncode}). Send a message to resume.")
                self.set_status("idle")
                self.m.push_session(self.id)

    async def stop(self):
        self.stopping = True
        p = self.proc
        if p and p.returncode is None:
            p.stdin.close()
            try:
                await asyncio.wait_for(p.wait(), 4)
            except asyncio.TimeoutError:
                p.kill()

    # ---- inbound --------------------------------------------------------
    def handle(self, m):
        self.last = time.time()
        t, parent = m.get("type"), m.get("parent_tool_use_id")
        if t == "stream_event":
            if not parent:
                self.stream(m["event"])
        elif t == "assistant":
            self.assistant(m, parent)
        elif t == "user":
            self.tool_results(m, parent)
        elif t == "result":
            self.result(m)
        elif t == "rate_limit_event":
            i = m.get("rate_limit_info") or {}
            self.limit = (i.get("resetsAt") or 0) if i.get("status") == "rejected" and not i.get("isUsingOverage") else None
        elif t == "control_request":
            self.request(m)
        elif t == "control_cancel_request":
            if self.perms.pop(m.get("request_id"), None):
                self.m.hub.send(ch="perm_done", sid=self.id, rid=m["request_id"])
                if self.status == "waiting":
                    self.settle()
        elif t == "control_response":
            r = m["response"]
            f = self.waiters.get(r["request_id"])
            if f and not f.done():
                if r["subtype"] == "success":
                    f.set_result(r.get("response") or {})
                else:
                    f.set_exception(RuntimeError(r.get("error", "request failed")))
        elif t == "system" and m.get("subtype") == "init":
            self.turn = True
            if self.status == "idle":               # a queued message or finished background task
                self.set_status("working")
            if not self.row["started"]:
                self.m.db.update(self.id, started=1)
                shutil.rmtree(FORKS / self.id, ignore_errors=True)      # copied into its own transcript now
            if self.ran_on == "claude" and self.lanes(self.row).get("claude", {}).get("new"):
                self.lane("claude", new=None)
        elif t == "system" and m.get("subtype") == "thread":            # from here on: a bridge, see bridge.py
            self.lane(self.ran_on, thread=m["id"])
        elif t == "system" and m.get("subtype") == "usage":
            self.calls += 1
            self.out_live += m["output"]
            self.cache(context=m["context"], window=m["window"])
        elif t == "system" and m.get("subtype") == "models":
            self.m.providers.learn(self.ran_on.split(":")[0], m["models"])
        elif t == "system" and m.get("subtype") == "mode":
            self.m.db.update(self.id, mode=m["mode"])
            self.m.push_session(self.id)
        elif t == "system" and str(m.get("subtype")).startswith("task_"):
            self.agent(m)
        elif t == "system" and m.get("subtype") == "status" and m.get("status") == "compacting":
            self.live = {"kind": "compacting", "text": ""}
            self.m.hub.send(ch="live", sid=self.id, start="compacting")
        elif t == "system" and m.get("subtype") == "compact_boundary" and not parent:
            if self.ran_on == "claude":
                self.squeezed = self.squeezed or self.row
                self.m.db.update(self.id, compacted=1)
            self.record(t="notice", text="Conversation compacted to free up context.")

    def agent(self, m):
        """Subagents starting, working and finishing. Background shell commands are tasks too, and are skipped."""
        tid, sub, u = m.get("task_id"), m["subtype"], m.get("usage") or {}
        if sub == "task_started" and m.get("task_type") == "local_agent" and m.get("tool_use_id"):
            self.agents[tid] = {"id": m["tool_use_id"], "task": tid, "name": m.get("description") or ""}
            self.record(t="agent", id=m["tool_use_id"], task=tid, status="running", background=bool(m.get("is_backgrounded")))
        elif tid not in self.agents:
            return
        elif sub == "task_progress":
            a = self.agents[tid]
            a.update(now=m.get("description", ""), tokens=u.get("total_tokens", 0), tools=u.get("tool_uses", 0))
            self.m.hub.send(ch="agent", sid=self.id, agent=a)
            return
        elif sub == "task_notification":
            a = self.agents.pop(tid)
            self.clear_perms(lambda p: p["agent"] == tid)
            if self.status == "waiting":
                self.settle()
            self.record(t="agent", id=a["id"], task=tid, status=m.get("status", "completed"), tokens=u.get("total_tokens") or a.get("tokens", 0),
                        tools=u.get("tool_uses") or a.get("tools", 0), summary=(m.get("summary") or "")[:MAX_RESULT])
        else:
            return
        self.m.push_session(self.id)

    def stream(self, e):
        k = e["type"]
        if k == "content_block_start":
            b = e["content_block"]
            self.live = {"kind": b["type"], "text": "", "name": b.get("name", "")}
            self.m.hub.send(ch="live", sid=self.id, start=b["type"], name=b.get("name", ""))
        elif k == "content_block_delta":
            d = e["delta"]
            s = d.get("text") or d.get("thinking")
            if s:
                self.live["text"] = self.live.get("text", "") + s
                self.m.hub.send(ch="live", sid=self.id, d=s)
        elif k == "content_block_stop":
            self.live = {}
        elif k == "message_start":
            u = e["message"].get("usage", {})
            ctx = sum(u.get(x) or 0 for x in
                      ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            if ctx:
                self.called(u, e["message"].get("model") or "", ctx)
        elif k == "message_delta":
            self.out_live += (e.get("usage") or {}).get("output_tokens", 0)
            self.m.hub.send(ch="status", sid=self.id, status=self.status, output=self.out_live)

    def called(self, u, model, ctx):
        """A model call of the chat itself has begun: what it read from the cache, and what it had to store again."""
        row, now, new = self.row, time.time(), u.get("cache_creation") or {}
        if r := saving.rebuild(row, u, model, now):
            self.rebuild(model, *r)
        self.calls += 1
        self.stored += (u.get("cache_creation_input_tokens") or 0) + (u.get("input_tokens") or 0)
        ttl = 300 if new.get("ephemeral_5m_input_tokens") and not new.get("ephemeral_1h_input_tokens") else \
            saving.HOUR if new.get("ephemeral_1h_input_tokens") else row["cache_ttl"]
        self.cache(context=ctx, called=now, cached=now, cache_ttl=ttl, cache_model=model, compacted=0)
        if not row["window"] and self.ran_on == "claude" and not self.m.db.get("autocompact", row["account"]):
            asyncio.ensure_future(self.size())

    async def size(self):
        """Asks the CLI how much context fits, for the dial: a result says it too, but a first turn can take long. Costs no tokens.
        With a compaction point set, the CLI answers with that instead, so then the dial waits for the result."""
        try:
            n = (await self.control("get_context_usage")).get("maxTokens")
        except (RuntimeError, OSError, asyncio.TimeoutError):
            return
        if n and not self.row["window"]:
            self.cache(window=n)

    def cache(self, **f):
        """Stores what is known of the chat's cache and tells the pages."""
        self.m.db.update(self.id, **f)
        self.m.hub.send(ch="context", sid=self.id, **f)

    def rebuild(self, model, cause, tokens):
        self.rebuilt.append({"cause": cause, "tokens": tokens})
        self.m.db.add_rebuild(self.id, self.ran_as or self.row["account"], saving.plain(model), cause, tokens)

    def assistant(self, m, parent):
        if not parent:
            self.live = {}
        if m["message"].get("model") != "<synthetic>":            # what the CLI says itself, such as that a limit was reached
            self.sent = None
        if parent and (u := m["message"].get("usage")):          # one message comes in several parts
            self.agent_calls[m["message"].get("id")] = (u.get("cache_creation_input_tokens") or 0) + (u.get("input_tokens") or 0)
        for b in m["message"]["content"]:
            if b["type"] == "text" and not parent:
                self.said = b["text"]
                self.record(t="text", text=b["text"], **({"local": True} if self.ran_on == "local:" else {}))
            elif b["type"] == "thinking" and b.get("thinking") and not parent:
                self.record(t="think", text=b["thinking"])
            elif b["type"] == "tool_use":
                self.record(t="tool", id=b["id"], name=b["name"], input=b["input"], parent=parent)

    def tool_results(self, m, parent):
        c = m["message"]["content"]
        if isinstance(c, str):
            return
        for b in c:
            if b.get("type") == "tool_result":
                s, pics = flatten(b.get("content")), pictures.keep(self.id, b.get("content"))
                self.record(t="done", id=b["tool_use_id"], error=bool(b.get("is_error")), text=s[:MAX_RESULT],
                            cut=max(0, len(s) - MAX_RESULT), parent=parent, **({"images": pics} if pics else {}))

    def result(self, m):
        usage = m.get("model_usage_since_last_result")
        if usage is None:
            usage = m.get("modelUsage", {})
        usage, self.booked = saving.minus(usage, self.booked), {}
        row = self.row
        if self.squeezed:
            self.compacted(usage)
        owner = row["account"] if self.ran_on == "local:" else (self.ran_as or row["account"]) if self.ran_on == "claude" else self.ran_on
        self.m.db.add_turn(self.id, owner, "chat", usage, (row.get("effort") or "", self.calls, len(self.agent_calls)))
        win = max([u.get("contextWindow") or 0 for u in usage.values()] or [0])
        self.m.db.update(self.id, updated=time.time(), **({"window": win} if win else {}))
        self.live, self.out_live, self.opened, self.notes = {}, 0, 0, 0
        # A background agent's request outlives the turn, as does an async question unless an error or switch ends it.
        self.clear_perms(lambda p: not p["agent"] and (bool(m.get("is_error")) or (not m.get("queued_turn_count") and bool(self.then)) or not p.get("later")))
        cost = sum(u.get("costUSD", 0) for u in usage.values())
        self.record(t="result", ms=m.get("duration_ms"), error=bool(m.get("is_error")),
                    text=str(m.get("result") or "") if m.get("is_error") else "",
                    output=sum(u.get("outputTokens", 0) for u in usage.values()),
                    cost=cost if cost or self.ran_on == "claude" else None,      # None: no price is known
                    calls=self.calls, agent_calls=len(self.agent_calls), rebuilt=self.rebuilt)
        self.calls, self.stored, self.agent_calls, self.rebuilt = 0, 0, {}, []
        self.turn = bool(m.get("queued_turn_count"))
        move, self.then = (None, self.then) if self.turn else (self.then, None)
        on = not self.turn and not self.halted and not move and not m.get("is_error") and self.next()
        self.settle()
        if m.get("is_error") and self.ran_on != "local:" and self.limited(m):
            self.m.db.update(self.id, limit_until=self.limit or time.time() + RECHECK)
            self.hold()
            row = self.row
            if not move and row["fallback"]:
                move = {**json.loads(row["fallback"]), "go": True}
                self.m.db.update(self.id, fallback="")
            self.m.tell(self.id, "done", "Reached a usage limit and goes on with the next account." if move else f"Reached a usage limit. Continues by itself at {clock(row['limit_until'])}." if row["autocontinue"]
                        else "Stopped: a usage limit was reached.")
        elif (not self.turn and not self.halted and not move and not m.get("is_error") and not self.perms
              and row.get("provider") in ("gemini", "local") and not row.get("run") and (question := choice_question(self.said))):
            self.put_up({"rid": uuid.uuid4().hex, "tool": "AskUserQuestion", "input": {"questions": [question]},
                         "agent": "", "agent_name": "", "description": "", "reason": "", "suggestions": [], "later": True})
        elif not self.turn and not self.halted and not on and not self.perms:
            self.m.tell(self.id, "done", flat(m.get("result") if m.get("is_error") else self.said) or "Done.")
        self.said = ""
        self.halted = False
        self.m.push_session(self.id)
        if move:
            asyncio.ensure_future(self.move(move))

    def hold(self):
        """A message that a limit refused before anything answered it waits like a queued one, where it can be changed."""
        x, self.sent = self.sent, None
        if x and not x["by"]:
            self.record(t="unsent", of=x["seq"])
            self.m.enqueue(self.id, {k: x[k] for k in ("text", "images", "refs")}, first=True)

    def cut(self):
        """Whether an error, a limit among them, ended the last turn with its work unfinished. A message that came back unsent began none."""
        evs = self.m.db.events(self.id, limit=400, kinds=("user", "unsent", "result"))
        gone = {e["of"] for e in evs if e["t"] == "unsent"}
        cut = who = None
        for e in evs:
            if e["t"] == "user":
                who = e["seq"]
            elif e["t"] == "result" and who not in gone:
                cut = e.get("error")
        return bool(cut)

    def go_on(self):
        """Carries on after a limit: with the work it cut off, else with the messages that wait. Those follow by themselves."""
        if self.cut():
            asyncio.ensure_future(self.send(CONTINUE, by="autocontinue", now=True))
            return True
        return self.next()

    def follow(self, account):
        """The chat is in another account's list now. A window that shows it goes along; one busy elsewhere is left alone."""
        if any(self.id in c.watch and not c.account for c in self.m.hub.clients.values()):
            self.m.use(account)

    async def move(self, to):
        """A switch that Claude or a limit set off, and then on with the work."""
        to = dict(to)
        go = to.pop("go", False)
        try:
            await self.configure(**to)
        except Exception as e:
            self.record(t="notice", level="error", text=str(e) or repr(e))
            return
        if "account" in to:
            self.follow(to["account"])
        if not self.turn and (not go or not self.go_on()):
            self.next()
        self.settle()

    def compacted(self, usage):
        """A compaction reads the chat once more in a call the CLI does not show. What nobody else stored in this turn was that
        call's: with a cold cache, all of it."""
        was, self.squeezed = self.squeezed, None
        model = max(usage, key=lambda k: usage[k].get("cacheCreationInputTokens", 0) + usage[k].get("inputTokens", 0), default="")
        size = sum(u.get("cacheCreationInputTokens", 0) + u.get("inputTokens", 0) for u in usage.values()) - self.stored - sum(self.agent_calls.values())
        if size >= max(3 * saving.NOISE, was["context"] // 2):                   # its own instructions are about 2k
            self.rebuild(model, saving.cause({**was, "compacted": 0}, model, time.time()), min(size, was["context"]))
        if self.row["compacted"]:                                                # nothing was called since, so the size is not known
            asyncio.ensure_future(self.weigh())

    async def weigh(self):
        """Asks the CLI how big the context is. Costs no tokens."""
        try:
            n = (await self.control("get_context_usage")).get("totalTokens")
        except (RuntimeError, OSError, asyncio.TimeoutError):
            return
        if n and self.row["compacted"]:
            self.cache(context=n, compacted=1)

    def limited(self, m):
        """Whether a plan limit ended this turn. Spending caps do not lift by waiting, so they are left out."""
        s = str(m.get("result") or "")
        if m.get("limited"):
            return True
        return "spend limit" not in s and "credits" not in s.lower() and (
            self.limit is not None or bool(re.search(r"hit your [\w -]*limit|usage limit reached", s, re.I)))

    def respond(self, rid, body):
        self.write({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": body}})

    def folders(self, hook):
        """Folder access of a project, or of an agent in a run. A failed check blocks the call rather than letting it through."""
        try:
            row, home = self.row, self.m.config_dir(self.ran_as or self.row["account"])
            no = projects.plain_limit(hook, (UPLOADS,)) if projects.is_plain(row["cwd"]) else self.m.runs.fence(row, hook) if row["run"] else \
                projects.limit(row["cwd"], hook, (SKILL_PLUGIN, home / "skills", home / "plugins", UPLOADS))
        except Exception as e:
            no = "deny", f"Parachute could not check folder access: {e}"
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": no[0],
                                       "permissionDecisionReason": no[1]}} if no else {}

    def request(self, m):
        r, rid = m["request"], m["request_id"]
        if r.get("subtype") == "mcp_message" and r.get("server_name") == "parachute":
            if window.slow(r["message"]):
                asyncio.ensure_future(self.later(rid, r["message"], self.proc))
            else:
                self.respond(rid, {"mcp_response": window.reply(self, r["message"])})
            return
        if r.get("subtype") == "hook_callback":
            self.respond(rid, self.folders(r["input"]))
            return
        if r.get("subtype") == "can_use_tool" and r["tool_name"] in (window.NAME, reach.FULL, runs.FULL):       # the last two ask by themselves: consent()
            self.respond(rid, {"behavior": "allow", "updatedInput": r["input"]})
            return
        if r.get("subtype") != "can_use_tool":
            self.write({"type": "control_response", "response": {
                "subtype": "error", "request_id": rid, "error": "not supported by Parachute"}})
            return
        self.put_up({"rid": rid, "tool": r["tool_name"], "input": r["input"],
                           "description": r.get("description", ""),
                           "reason": r.get("decision_reason", ""),
                           "agent": r.get("agent_id") or "",           # the subagent that asks, by its task id
                           "agent_name": self.agents.get(r.get("agent_id"), {}).get("name", ""),
                           "later": bool(r.get("later")),
                           "suggestions": r.get("permission_suggestions") or []})

    def put_up(self, p):
        """Shows the user a request."""
        self.perms[p["rid"]] = p
        self.m.hub.send(ch="perm", sid=self.id, perm=p)       # first, so the notice knows who asks
        self.set_status("waiting")
        self.m.tell(self.id, "ask", asking(p))

    async def later(self, rid, msg, proc):
        out = await window.later(self, msg)
        if self.proc is proc and proc.returncode is None:
            self.respond(rid, {"mcp_response": out})

    async def consent(self, tool, inp, always=({"type": "reach"},)):
        """Asks the user for Parachute itself. Returns "" for yes, else what to tell the model. `always` are the ways to say yes for good."""
        rid = uuid.uuid4().hex
        fut = self.consents[rid] = asyncio.get_running_loop().create_future()
        self.put_up({"rid": rid, "tool": tool, "input": inp, "description": "", "reason": "", "agent": "", "agent_name": "",
                     "suggestions": list(always)})
        return await fut

    def consented(self, rid, no):
        """Whether `rid` was a request of Parachute itself, which is then answered."""
        fut = self.consents.pop(rid, None)
        if fut and not fut.done():
            fut.set_result(no)
        return bool(fut)

    def clear_perms(self, which=lambda p: True):
        for rid in [k for k, p in self.perms.items() if which(p)]:
            self.perms.pop(rid)
            self.consented(rid, "The user stopped this.")
            self.m.hub.send(ch="perm_done", sid=self.id, rid=rid)

    def drop_later(self):
        if not self.turn and any(p.get("later") for p in self.perms.values()):
            self.clear_perms(lambda p: p.get("later"))
            self.settle()

    # ---- user actions ---------------------------------------------------
    @property
    def busy(self):
        return self.turn or self.status == "starting"

    def next(self):
        """Starts on the oldest waiting message. The turn is marked as running at once, so nothing slips in before it."""
        if not (q := self.m.queue.get(self.id)):
            return False
        self.turn, x = True, self.m.unqueue(self.id, q[0]["id"])
        asyncio.ensure_future(self.send(x["text"], x["images"], x["refs"], now=True, fresh=True))
        return True

    async def push(self, qid=None):
        """Sends a waiting message now, or all of them in order. While Claude works they join its turn at the next step."""
        ids = [x["id"] for x in self.m.queue.get(self.id, ())] if qid is None else [qid]
        if qid is None and not self.busy:
            ids = ids[:1]                                   # the others follow by themselves, a turn each
        for i in ids:
            if x := self.m.unqueue(self.id, i):
                await self.send(x["text"], x["images"], x["refs"], now=True)

    async def send(self, text, images=(), refs=(), auto=False, by="", now=False, fresh=False, expected_local=..., answered=False):
        """Send a prompt. While Claude works it waits for the turn to end, unless `now`: then it joins the turn.
        `fresh` marks one from the queue that starts a turn of its own."""
        text = text.strip()
        if not text and not images and not refs:
            return
        if not auto and not by and not fresh and not answered and any(p.get("later") for p in self.perms.values()):
            self.clear_perms(lambda p: p.get("later"))
            self.settle()
        row, held = self.row, False
        if expected_local is not ... and expected_local != (row["model"] if row["provider"] == "local" else None):
            self.record(t="notice", level="error", text="The model changed. Check the selected model and send again.")
            return
        if row["provider"] == "local" and not fresh:
            if by or auto:
                self.record(t="notice", text="Send a message to start the local model.")
                return
            from . import local_models
            reason = "Local models currently accept text only." if images else await asyncio.to_thread(local_models.reason, row["model"])
            current = self.row
            if not current:
                return
            if any(current[k] != row[k] for k in ("account", "provider", "model")):
                reason = "The chat changed during the memory check. Please send again."
            if reason:
                self.record(t="notice", level="error", text=reason)
                return
            now = False  # Local inference cannot steer a turn already in progress.
        if row["limit_until"] > time.time() and not self.busy and not now:
            if to := self.m.wish(text, row):                 # the one it is said to cannot read it, so it is done here
                try:
                    await self.configure(**to)
                    if "account" in to:
                        self.follow(to["account"])
                except (ValueError, RuntimeError) as e:
                    self.record(t="notice", level="error", text=str(e))
                    held = True
            else:
                held = True                                  # it would be refused: it waits for the limit to end
        if held or self.busy and not now:
            try:
                pictures.check(images)
            except ValueError as e:
                self.record(t="notice", level="error", text=str(e))
                return
            self.m.enqueue(self.id, {"text": text, "images": list(images), "refs": list(refs)})
            return
        self.auto = auto
        if not auto and not by:
            self.offered = False
        if not self.turn:
            self.halted = False
        try:
            names = pictures.save(self.id, images)
        except ValueError as e:
            self.record(t="notice", level="error", text=str(e))
            return
        row = self.row
        if text and (row["title"] == "New session" or row["cleared"] and json.loads(row["cleared"])["auto"]):
            self.m.db.update(self.id, title=titled(text) or "New session")
        self.m.db.update(self.id, updated=time.time(), limit_until=0)
        self.limit, self.sent = None, None
        seq = self.record(t="user", **({"by": by} if by else {}), **({"local": True} if row["provider"] == "local" else {}),
                    text=text, images=names, ahead=not fresh and self.status in ("working", "waiting"),
                    refs=[{"label": str(r.get("label", ""))[:80], "text": str(r.get("text", ""))[:300]} for r in refs])
        full = "\n\n".join([*(f"<reference from=\"{str(r.get('label', ''))[:80]}\">\n{str(r.get('text', ''))[:40000]}\n</reference>"
                              for r in refs), text or "See the image."])
        if row["seed"]:
            full = row["seed"] + "\n\n" + full
        self.sent = {"seq": seq, "text": text, "images": list(images), "refs": list(refs), "by": by}
        row = self.mend()
        lane, missed = providers.lane(row), self.missed(row)
        full = missed + full
        self.m.push_session(self.id)
        try:
            await self.start()
            if (lane == "local:" or self.ran_on == "local:") and (self.ran_on != lane or self.row["model"] != row["model"]):
                raise ValueError("The model changed. Check the selected model and send again.")
            content = full if not images else [
                *({"type": "image", "source": {"type": "base64", "media_type": i["type"], "data": i["data"]}}
                  for i in images), {"type": "text", "text": full}]
            self.turn = True
            if self.status != "waiting":
                self.set_status("working")
            self.write({"type": "user", "message": {"role": "user", "content": content}})
            await self.proc.stdin.drain()
            if row["seed"]:
                self.m.db.update(self.id, seed="")
            if row["cleared"]:
                self.m.forget_cleared(self.id)
            if missed or lane != "claude":
                self.lane(lane, seq=None, on=1)
        except Exception as e:
            self.record(t="notice", level="error", text=str(e) or repr(e))
            self.turn = False
            self.settle()

    def answer(self, rid, allow, message="", updated=None, always=False):
        p = self.perms.pop(rid, None)
        if not p:
            return
        if p.get("later"):
            if self.ran_on.startswith("chatgpt:") and self.proc and self.proc.returncode is None:
                self.respond(rid, {"behavior": "allow" if allow else "deny", "message": message})
            self.m.hub.send(ch="perm_done", sid=self.id, rid=rid)
            self.settle()
            if allow:
                got = (updated or {}).get("answers") or {}
                reply = "\n\n".join(f"{q['question']}\n→ {got[q['question']]}" for q in p["input"].get("questions") or [] if got.get(q["question"]))
                if reply:
                    local = self.row["model"] if self.ran_on == "local:" else None
                    asyncio.ensure_future(self.send(reply, now=True, answered=True, expected_local=local))
            return
        if allow:
            resp = {"behavior": "allow", "updatedInput": updated or p["input"]}
            if always and p["suggestions"]:
                resp["updatedPermissions"] = p["suggestions"]
        else:
            resp = {"behavior": "deny", "message": message or "The user declined this. Ask what they want instead."}
        if self.consented(rid, resp.get("message", "")):
            if allow and always:
                self.m.db.update(self.id, reach="auto")
                self.m.push_session(self.id)
        else:
            self.respond(rid, resp)
        self.m.hub.send(ch="perm_done", sid=self.id, rid=rid)
        self.settle()

    async def interrupt(self):
        if self.status == "idle":
            return
        if not (self.proc and self.proc.returncode is None):
            self.clear_perms()
            self.settle()
            return
        self.halted = self.turn
        asking = {p["agent"] for p in self.perms.values() if p["agent"]}
        self.clear_perms(lambda p: not p["agent"])
        self.settle()
        try:
            if self.turn:
                await self.control("interrupt", timeout=8)
            else:                                   # only agents are left, held up by their requests
                for tid in asking:
                    await self.control("stop_task", timeout=8, task_id=tid)
        except (asyncio.TimeoutError, RuntimeError, ConnectionError):
            await self.stop()

    async def configure(self, **f):
        """Change provider, login, model, effort, mode, lean or account. Live where the CLI allows it."""
        self.drop_later()
        row = self.row
        limited = row["limit_until"] > time.time()
        turned = self.turn_to(row, f)
        old = self.m.owner(self.id)
        moved = f.get("account", old) != old
        if limited and (turned or moved or "model" in f):       # another limit counts there, if any
            f["limit_until"] = 0
        self.m.db.update(self.id, **f, **({"cached": 0} if moved else {}))      # another account cannot read this one's cache
        if moved:
            self.m.owners.pop(self.id, None)
            self.m.hub.send(old, ch="gone", sid=self.id)          # its old account's phones no longer list it
        if turned:
            self.record(t="turned", was=row["provider"], provider=f["provider"], text=turned)
        runs = self.proc and self.proc.returncode is None
        if runs and (turned or moved and limited):     # the next message starts the other one, and waits for this to end
            self.stopping = True
            asyncio.ensure_future(self.stop())
        if "limit_until" in f and f.get("provider", row["provider"]) != "local" and self.status == "idle" and (row["autocontinue"] and self.cut() or self.m.queue.get(self.id)):
            self.go_on() if row["autocontinue"] else self.next()
        if not runs or self.stopping:
            return
        if "lean" in f:
            await self.stop()                      # a launch flag: next message resumes. So is account, see start()
            return
        if "model" in f:
            await self.control("set_model", model=f["model"])
        if "mode" in f:
            await self.control("set_permission_mode", mode="default" if f["mode"] == "manual" else f["mode"])
        if "effort" in f and f["effort"]:
            await self.control("apply_flag_settings", settings={"effortLevel": f["effort"]})

    def turn_to(self, row, f):
        """Completes a change of provider or login in `f`: its model as last used here, and what is kept of the one left.
        Returns what to tell the user, or "" when it is no such change."""
        p = f.get("provider") or row["provider"]
        if p not in providers.NAMES:
            raise ValueError("Unknown provider")
        if p == "local" and row["run"]:
            raise ValueError("Local models support text chat only.")
        if "model" in f and f["model"] and (providers.of(f["model"]) == "local") != (p == "local"):
            raise ValueError("Select the model with its provider.")
        if "local" in (p, row["provider"]) and (p != row["provider"] or f.get("model", row["model"]) != row["model"]) and not self.quiet:
            raise ValueError("Finish this reply and any queued messages before switching local models.")
        if p in ("claude", "local"):
            f.pop("login", None)
            if row["provider"] == p:
                f.pop("provider", None)
                return ""
            f["login"] = ""
        else:
            f["login"] = f.get("login") or (row["login"] if p == row["provider"] else self.m.providers.usual(p, row["account"]))
            name = self.m.providers.login(p, f["login"])["name"]
            if (p, f["login"]) == (row["provider"], row["login"]):
                f.pop("login"), f.pop("provider", None)
                return ""
            if not self.m.providers.known.get(p, {}).get("ready"):
                raise ValueError(f"{providers.NAMES[p]} is not signed in yet: Settings, Accounts.")
        if self.status != "idle" or self.agents:
            raise ValueError("Wait for this reply to finish, then switch.")
        f["provider"] = p
        old, new = providers.lane(row), providers.lane({**row, **f})
        all_ = self.lanes(row)
        seq = self.m.db.one("select coalesce(max(seq),0) n from events where sid=?", self.id)["n"]
        was = all_.get(old, {})
        all_[old] = {**was, "model": row["model"], "effort": row["effort"], "was": {k: row[k] for k in CONTEXT}, **({} if "seq" in was or was.get("new") else {"seq": seq})}
        here = all_.setdefault(new, {"new": 1} if new == "claude" else {"seq": 0})
        # A highlight opened locally may still have its first prompt waiting.
        if old == "local:" and row["seed"]:
            all_[old]["seed"], f["seed"] = row["seed"], ""
        if new == "local:" and "seed" in here:
            f["seed"] = here.pop("seed")
        same = p == row["provider"] and {"model": row["model"], "effort": row["effort"]}       # another login of the same provider
        model, effort = self.m.providers.default(p, row["account"])
        f.setdefault("model", (same or here).get("model") or model)
        f.setdefault("effort", (same or here).get("effort") or effort)
        f.update(here.get("was") or dict.fromkeys(CONTEXT, 0) | {"cache_ttl": saving.HOUR, "cache_model": ""})
        f["lanes"] = json.dumps(all_)
        if p == "local":
            return "Now using a local model. Local turns stay out of subscription handoffs."
        return f"Now with {providers.NAMES[p]}{f' ({name})' if p != 'claude' and len(self.m.providers.logins(p)) > 1 else ''}, {self.m.providers.called(p, f['model'])}." + (
            " Local messages are excluded from this handoff." if row["provider"] == "local" else
            " It is given this conversation with your next message." if row["started"] else "") + (
            " ChatGPT answers without access to project files." if p == "chatgpt" and projects.restricted(row["cwd"]) else "")

    async def side(self, question):
        """A question with this conversation's context that leaves no trace in it."""
        await self.wake()
        return await self.aside(question)

    async def aside(self, question):
        """The question itself. It reads the chat's cache like a message does, which starts the hour again."""
        row = self.row
        model = self.m.resolve(row["model"])
        r = await self.control("side_question", timeout=180, question=question)
        if row["provider"] != "claude":
            return r.get("response") or ""
        why = saving.cause(row, model, time.time())
        if row["called"] and not row["compacted"] and row["context"] >= saving.NOISE and (why != "other" or not row["cached"]):
            self.rebuild(model, why, row["context"])
        if row["called"] and not row["compacted"]:
            self.cache(cached=time.time(), **({"cache_model": model} if model else {}))
        return "" if r.get("synthetic") else r.get("response") or ""

    @property
    def quiet(self):
        """Nothing is running, waiting or asked in this chat."""
        return self.status == "idle" and not (self.turn or self.agents or self.perms or self.m.queue.get(self.id))

    async def clear(self):
        """Empties the chat. What was in it can be brought back until the next message."""
        self.drop_later()
        if self.m.queue.get(self.id):
            raise ValueError("Messages are waiting in this chat. Send or remove them, then clear it.")
        if not self.quiet:
            raise ValueError("Stop this reply or let it finish, then clear the chat.")
        if self.m.clear(self.id):
            await self.stop()                       # the next message starts a new process, and waits for this one to end

    async def recover(self):
        self.drop_later()
        if not self.row["cleared"]:
            raise ValueError("There is nothing to bring back. A new message after /clear replaces what was there.")
        if self.busy or self.status != "idle":
            raise ValueError("Wait for this reply to finish.")
        self.m.recover(self.id)
        await self.stop()

    async def spent(self):
        return ((await self.control("get_usage")).get("session") or {}).get("model_usage") or {}

    async def summarise(self):
        """One handoff of a big idle chat while its cache is warm, kept in the database for when the user is back later.
        The chat itself is not touched. A failure counts as the one try of this idle period."""
        row = self.row
        self.m.db.update(self.id, summary="", summary_at=0, summary_for=row["called"])
        woke = await self.wake()
        try:
            before = await self.spent()
            text = await self.aside(saving.SUMMARY)
            used = saving.minus(await self.spent(), before)
            self.booked = used                                  # the next result of this process has it in too
            self.m.db.add_turn(self.id, self.ran_as or row["account"], "summary", used)
            if text and self.row["called"] == row["called"]:    # nobody wrote meanwhile
                self.m.db.update(self.id, summary=text, summary_at=time.time())
        finally:
            if woke and self.quiet:
                await self.stop()
            self.m.push_session(self.id)


class Manager:
    def __init__(self, db, hub, claude):
        self.db, self.hub, self.claude = db, hub, claude
        self.open, self.owners = {}, {}
        self.queue = {}                          # chat -> messages waiting for its turn to end, kept in the database too
        for r in db.all("select * from queue order by id"):
            self.queue.setdefault(r["sid"], []).append({**json.loads(r["body"]), "id": r["id"]})
        hub.owner = self.owner
        self.catalog = {"models": [], "commands": [], "agents": []}
        self.notifier = Notifier(db, hub)
        self.providers = providers.Providers(self)
        self.key = secrets.token_urlsafe(24)     # lets the program of a chat reach Parachute's tool, for this run of the server
        self.limits = None                       # set by the app, for autocontinue
        self.writing = None                      # the task that writes summaries
        self.runs = runs.Runs(self)

    def account_dir(self, aid):
        for a in self.db.get("accounts"):
            if a["id"] == aid:
                return a["dir"]
        raise ValueError(f"Unknown account: {aid}")

    @property
    def account(self):
        """The account in use: its chats are the ones on show, and new chats start on it."""
        aid = self.db.get("account")
        return aid if any(a["id"] == aid for a in self.db.get("accounts")) else "main"

    def use(self, aid):
        """Shows another account's chats, tabs and settings. Chats stay with their account and keep working."""
        self.account_dir(aid)
        self.db.set("account", aid)
        self.tell_settings()
        self.hub.send("", ch="account", id=aid)

    def owner(self, sid):
        """The account of a chat. Kept in memory, as it is asked for every word that streams."""
        if sid not in self.owners:
            r = self.db.one("select account from sessions where id=?", sid)
            if not r:
                return ""
            self.owners[sid] = r["account"]
        return self.owners[sid]

    def tell_settings(self):
        """Every device hears about its own account's settings."""
        for a in {c.account for c in self.hub.clients.values()}:
            self.hub.send(a, ch="settings", settings=self.db.settings(a))

    def config_dir(self, aid):
        return Path(self.account_dir(aid) or Path.home() / ".claude")

    def transcript(self, row):
        """Where the CLI saved this conversation, whichever account wrote it."""
        hits = [Path(row["resume_path"])] if row["resume_path"] and Path(row["resume_path"]).exists() else []
        for a in self.db.get("accounts"):
            hits += (self.config_dir(a["id"]) / "projects").glob(f"*/{row['claude_id'] or row['id']}.jsonl")
        return max(hits, key=lambda p: p.stat().st_mtime, default=None)

    def lost(self, row):
        """Whether Claude would resume a conversation it does not have: another provider gave the chat's first answer, or the file is gone."""
        return bool(row["provider"] == "claude" and row["started"] and not Session.lanes(row).get("claude", {}).get("new") and not self.transcript(row))

    def rehome(self, aid):
        """Gives the chats of an account that is being removed to Main, with their transcripts, which live in its folder."""
        def kept(row):
            path = self.transcript(row)
            if path and path.is_relative_to(self.config_dir(aid)):
                KEPT.mkdir(exist_ok=True)
                return str(shutil.copy2(path, KEPT / path.name))
        for row in self.db.all("select * from sessions where account=?", aid):
            if path := kept(row):
                self.db.update(row["id"], resume_path=path)
            if row["cleared"] and (path := kept({**row, **(was := json.loads(row["cleared"]))})):
                self.db.update(row["id"], cleared=json.dumps({**was, "resume_path": path}))
            self.db.update(row["id"], account="main")
            self.owners.pop(row["id"], None)

    def learn(self, info):
        cat = {"models": info.get("models", []),
               "agents": [{"name": a["name"], "description": (a.get("description") or "")[:300]} for a in info.get("agents", [])],
               "commands": [{"name": c["name"], "description": (c.get("description") or "")[:200],
                             "hint": c.get("argumentHint", "")} for c in info.get("commands", [])]}
        if cat != self.catalog:
            self.catalog = cat
            self.db.set("catalog", cat)
            self.hub.send(ch="catalog", catalog=cat)

    def resolve(self, model):
        """The full name of a model chosen by a short one, "" when it is not known."""
        m = next((x for x in self.catalog["models"] if x.get("value") == model), {})
        return saving.plain(m.get("resolvedModel") or (model if str(model).startswith("claude-") else ""))

    def get(self, sid):
        if sid not in self.open:
            row = self.db.one("select * from sessions where id=?", sid)
            if not row:
                raise KeyError(sid)
            self.open[sid] = Session(self, row)
        return self.open[sid]

    def mcp_url(self, sid):
        return f"http://127.0.0.1:{PORT}/mcp/{self.key}/{sid}"

    def wish(self, text, row):
        """What "switch to ChatGPT and go on" asks for, as a change to this chat, or None. Only plain words count: this is for a
        chat whose provider has hit its limit and cannot be asked."""
        t = " ".join(text.lower().split())
        if len(t) > 400 or not re.search(r"\b(switch|change|move|swap|go|continue|carry on|resume|use|try|pick)\b", t):
            return None
        said = lambda names: re.search(rf"\b(?:to|with|on|in|using|use|try)\s+(?:(?:the|my|our|a)\s+)?(?:{'|'.join(re.escape(n.lower()) for n in names)})(?!\w)", t)
        words = {"chatgpt": ("chatgpt", "chat gpt", "gpt", "openai", "codex"), "gemini": ("gemini", "google", "antigravity"), "claude": ("claude", "anthropic")}
        p = next((p for p, w in words.items() if p != row["provider"] and said(w)), None)
        for q in (p,) if p else (row["provider"], *(q for q in words if q != row["provider"])):
            for a in self.db.get("accounts") if q == "claude" else self.providers.logins(q):
                full = (f"{w} {a['name']}" for w in words[q])
                if said((a["name"], *full)) and a["id"] != (row["account"] if q == "claude" else row["login"] if q == row["provider"] else ""):
                    return {**({"provider": q} if q != row["provider"] else {}), **({"account": a["id"]} if q == "claude" else {"login": a["id"]})}
        return {"provider": p} if p else None

    def create(self, cwd, account="", title="New session", sid=None, started=0, **o):
        account = account or self.account
        self.account_dir(account)
        sid = sid or str(uuid.uuid4())
        now = time.time()
        self.owners.pop(sid, None)
        g = lambda k: self.db.get(k, account)
        here = {} if o.get("provider") or o.get("model") else projects.start(cwd)          # a project's exception from the settings
        p = o.get("provider") or (providers.of(o["model"]) if o.get("model") else here.get("provider") or g("provider"))
        if p not in providers.NAMES or p not in ("claude", "local") and not self.providers.known.get(p, {}).get("ready"):
            p, here = "claude", {}
        if p == "gemini" and projects.is_plain(cwd) and not o.get("provider") and not o.get("model"):       # the usual choice, but it cannot run there
            p = "claude"
        login = o.get("login") or here.get("login") or ""
        if p in ("claude", "local") or all(x["id"] != login for x in self.providers.logins(p)):
            login = "" if p in ("claude", "local") else self.providers.usual(p, account)
        model, effort = self.providers.default(p, account)
        model = o.get("model") or here.get("model") or model
        if model and (providers.of(model) == "local") != (p == "local"):
            raise ValueError("Select the model with its provider.")
        mode = o.get("mode") or g("mode")
        if projects.is_plain(cwd) and mode in ("plan", "acceptEdits"):       # nothing to plan or edit there, and no tool to end a plan with
            mode = "manual"
        lanes = {} if p == "claude" else {f"{p}:{login}": {"on": 1}, "claude": {"new": 1}}
        self.db.run("insert or replace into sessions(id,title,cwd,account,model,effort,mode,lean,autocontinue,created,updated,started,provider,login,lanes,reach) "
                    "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", sid, title, str(cwd), account,
                    model, o.get("effort") or here.get("effort") or effort, mode,
                    int(o.get("lean", g("lean"))), int(o.get("autocontinue", g("autocontinue"))), now, now, started, p, login, json.dumps(lanes),
                    o["reach"] if o.get("reach") in reach.MODES else "off" if "reach" in o else g("reach"))
        if o.get("run"):
            self.db.update(sid, run=o["run"])
        self.push_session(sid)
        return self.view(sid)

    def enqueue(self, sid, item, first=False):
        q, body = self.queue.setdefault(sid, []), json.dumps(item, ensure_ascii=False)
        if first:
            n = min(0, self.db.one("select coalesce(min(id),0) i from queue")["i"]) - 1        # they are read back by number
            self.db.run("insert into queue(id, sid, body) values(?,?,?)", n, sid, body)
            q.insert(0, {**item, "id": n})
        else:
            self.db.run("insert into queue(sid, body) values(?,?)", sid, body)
            q.append({**item, "id": self.db.one("select max(id) i from queue")["i"]})
        self.push_session(sid)

    def unqueue(self, sid, qid):
        """Takes a message out of the queue. None if it was sent or removed meanwhile."""
        q = self.queue.get(sid, [])
        x = next((x for x in q if x["id"] == qid), None)
        if x:
            q.remove(x)
            self.db.run("delete from queue where id=?", qid)
            self.push_session(sid)
        return x

    def parallel(self, sid, passage="", source="", thread=(), keep=True, cwd=""):
        """A new chat that carries on separately from `sid`. With `keep` it knows the whole conversation so
        far; without, only the passage and what was asked about it. Nothing is sent until its first message.
        `sid` "new" is a highlight made with no chat open: it gets the default settings in `cwd`."""
        if sid == "new":
            g, keep = self.db.get, False
            p = g("provider")
            p = p if p in ("claude", "local") or self.providers.known.get(p, {}).get("ready") else "claude"
            model, effort = self.providers.default(p, self.account)
            src = {"title": source or "a file", "cwd": cwd, "account": self.account, "provider": p, "login": "", "model": model, "effort": effort, **{k: g(k) for k in ("mode", "lean", "autocontinue", "reach")}}
        else:
            src = self.db.one("select * from sessions where id=?", sid)
        if not src:
            raise KeyError(sid)
        new = str(uuid.uuid4())
        about = " ".join((passage or src["title"].removeprefix("Parallel: ")).split())[:50]
        fork, told = "", keep and src["started"] and (src["provider"] != "claude" or bool(Session.lanes(src).get("claude", {}).get("new")) or self.lost(src))
        if keep and not told:                                       # else the record of the conversation goes with its first message
            if src["started"]:
                fork = snapshot(self.transcript(src), new)
            elif src["fork_from"]:
                fork = snapshot(Path(src["fork_from"]), new)
        self.create(src["cwd"], src["account"], f"Parallel: {about}" if src["title"] != "New session" or passage else "New session",
                    sid=new, provider=src["provider"], login=src["login"], model=src["model"], effort=src["effort"], mode=src["mode"], lean=src["lean"], autocontinue=src["autocontinue"], reach=src["reach"])
        if told:
            self.db.update(new, lanes=json.dumps({"claude": {"new": 1}, **({} if src["provider"] == "claude" else {providers.lane(src): {"seq": 0}})}))
        self.db.update(new, fork_from=fork, seed="\n\n".join(x for x in (src["seed"] if keep else "", seed(passage, source, thread)) if x),
                       effort=src["effort"], **({k: src[k] for k in ("context", "window", "called", "cached", "cache_ttl", "cache_model", "compacted")} if keep and not told else {}))
        if keep:
            self.db.run("insert into events select ?,seq,ts,body from events where sid=?", new, sid)
            pictures.copy(sid, new)
            self.settle(new)
        note = f"Branched from \u201c{src['title']}\u201d. Both chats carry on separately." if keep else \
            f"Started from a highlight in \u201c{src['title']}\u201d. It knows only the passage and what you asked."
        self.db.add_event(new, {"t": "notice", "text": note})
        if passage:
            ref = [{"label": source[:80] or "highlight", "text": passage[:300]}]
            private = {"local": True} if src["provider"] == "local" else {}
            for n, x in enumerate(thread or [{"q": "", "a": ""}]):
                self.db.add_event(new, {"t": "user", "text": x["q"], "images": [], "refs": ref if not n else [], **private})
                if x["a"]:
                    self.db.add_event(new, {"t": "text", "text": x["a"], **private})
        self.push_session(new)
        return self.view(new)

    def fresh(self, sid, model=""):
        """A new chat that starts from the summary of `sid`, which stays as it is."""
        src = self.db.one("select * from sessions where id=?", sid)
        if not src:
            raise KeyError(sid)
        if not src["summary"] or src["summary_for"] != src["called"]:
            raise ValueError("There is no summary of this chat as it is now.")
        when, path = time.strftime("%Y-%m-%d %H:%M", time.localtime(src["summary_at"])), self.transcript(src)
        new = self.create(src["cwd"], src["account"], f"Continued: {src['title'].removeprefix('Continued: ')}"[:120], **({"model": model} if model else {"provider": src["provider"], "login": src["login"], "model": src["model"]}),
                          mode=src["mode"], lean=src["lean"], autocontinue=src["autocontinue"], reach=src["reach"])["id"]
        self.db.update(new, effort=src["effort"], seed=f"<summary of=\"an earlier chat\" written=\"{when}\">\n{src['summary']}\n</summary>\n"
                       "Carry on from this summary. Its facts were true when it was written." +
                       (f" If something you need is missing, search the full conversation at {path} for it; do not read it whole." if path else ""))
        self.db.add_event(new, {"t": "notice", "text": f"Started from the summary of \u201c{src['title']}\u201d written {when}. Claude gets it with your first message. The original chat is unchanged."})
        self.db.add_event(new, {"t": "text", "text": src["summary"]})
        self.push_session(new)
        return self.view(new)

    def clear(self, sid):
        """Sets the conversation aside: its events under another name, the rest of it in `cleared`. Numbers of events go on, so pages
        and other computers that show the chat notice. False when there is nothing to clear."""
        row = self.db.one("select * from sessions where id=?", sid)
        last = self.db.one("select coalesce(max(seq),0) n from events where sid=?", sid)["n"]
        if not last:
            return False
        if row["cleared"]:                                # nothing was answered since the last time: what was set aside then stays
            self.db.run("delete from events where sid=?", sid)
        else:
            first = self.db.one("select json_extract(body,'$.text') x from events where sid=? and json_extract(body,'$.t')='user' order by seq limit 1", sid)
            was = {**{k: row[k] for k in KEEP}, "auto": bool(first and row["title"] == titled(first["x"] or ""))}
            lanes = {} if row["provider"] == "claude" else {providers.lane(row): {"on": 1}, "claude": {"new": 1}}
            with self.db.together():
                self.db.run("update events set sid=? where sid=?", "cleared:" + sid, sid)
                self.db.update(sid, context=0, called=0, cached=0, cache_ttl=saving.HOUR, cache_model="", compacted=0, started=0,
                               claude_id=str(uuid.uuid4()), resume_path="", fork_from="", seed="", lanes=json.dumps(lanes),
                               summary="", summary_at=0, summary_for=0, unseen=0, cleared=json.dumps(was))
        self.mark(sid, "cleared", last + 1)
        return True

    def recover(self, sid):
        """Puts back what /clear set aside, in place of whatever came since."""
        was = json.loads(self.db.one("select cleared from sessions where id=?", sid)["cleared"])
        last = self.db.one("select coalesce(max(seq),0) n from events where sid=?", sid)["n"]
        with self.db.together():
            self.db.run("delete from events where sid=?", sid)
            self.db.run("update events set sid=? where sid=?", sid, "cleared:" + sid)
            self.db.update(sid, **{k: was[k] for k in KEEP}, cleared="")
        self.mark(sid, "recovered", last + 1)

    def mark(self, sid, t, seq):
        self.db.add_event(sid, {"t": t}, seq)
        self.hub.send(ch="session", sid=sid, ev={"t": t, "seq": seq, "ts": time.time()})
        self.push_session(sid)

    def forget_cleared(self, sid):
        """A new message took the place of what was cleared, so that is deleted: the events, their pictures, and the transcript, which goes
        to the Recycle Bin. One that was begun in a terminal is not ours and stays."""
        row = self.db.one("select * from sessions where id=?", sid)
        was = json.loads(row["cleared"])
        pics = {name for e in self.db.all("select body from events where sid=?", "cleared:" + sid) for name in pictures.NAME.findall(e["body"])}
        pics -= {name for e in self.db.all("select body from events where sid=?", sid) for name in pictures.NAME.findall(e["body"])}
        self.db.run("delete from events where sid=?", "cleared:" + sid)
        self.db.update(sid, cleared="")
        self.push_session(sid)
        recall.forget(sid)
        shutil.rmtree(FORKS / sid, ignore_errors=True)
        for name in pics:
            (pictures.BASE / sid / name).unlink(missing_ok=True)
        old = was["claude_id"] or sid
        if old == row["claude_id"] or was["resume_path"] and not Path(was["resume_path"]).is_relative_to(KEPT):
            return
        found = [KEPT / f"{old}.jsonl", *(p for a in self.db.get("accounts") for end in (".jsonl", "")
                                          for p in (self.config_dir(a["id"]) / "projects").glob(f"*/{old}{end}"))]
        asyncio.get_running_loop().run_in_executor(None, discard, [p for p in found if p.exists()])     # the message does not wait for it

    def saw(self, sids, account=""):
        """Chats that are being looked at: their replies are no longer new. One marked as unread by hand (2) stays so until it is opened."""
        for sid in sids:
            if account in ("", self.owner(sid)) and self.db.one("select 1 x from sessions where id=? and unseen=1", sid):
                self.db.update(sid, unseen=0)
                self.push_session(sid)

    def settle(self, sid):
        """A chat branched while it works must not show its unfinished steps as running for ever."""
        evs = self.db.events(sid, limit=10 ** 6, kinds=("tool", "done", "agent"))
        ended = {e["id"] for e in evs if e["t"] == "done"}
        state = {e["id"]: e for e in evs if e["t"] == "agent"}
        for e in evs:
            if e["t"] == "tool" and e["id"] not in ended:
                self.db.add_event(sid, {"t": "done", "id": e["id"], "error": False, "text": "Still running when this chat was branched.", "cut": 0, "parent": e.get("parent")})
        for i, e in state.items():
            if e["status"] == "running":
                self.db.add_event(sid, {**{k: v for k, v in e.items() if k not in ("seq", "ts")}, "status": "stopped"})

    def receive(self, new, src, events, cwd, path, where):
        """A chat copied from another computer: its whole history, to carry on from here. Without a transcript (`path`) Claude is
        given the record of it with the first message."""
        self.create(cwd, "", src["title"], sid=new, provider="claude")
        self.db.update(new, **({"fork_from": str(path), "context": src["context"], "window": src["window"]} if path else {"lanes": '{"claude": {"new": 1}}'}))
        rows = [(new, e.pop("seq"), e.pop("ts"), json.dumps({**e, "images": []} if e["t"] == "user" else e, ensure_ascii=False))
                for e in events]                                       # the pictures stay on the other computer
        self.db.run("begin")                                           # one write to disk instead of thousands
        self.db.c.executemany("insert into events values(?,?,?,?)", rows)
        self.db.run("commit")
        self.settle(new)
        self.db.add_event(new, {"t": "notice", "text": f"Copied from \u201c{src['title']}\u201d on {where}. What you write here stays here."})
        self.push_session(new)
        return self.view(new)

    def listed(self, sid, account):
        """Whether an account's list has this chat: not deleted, archived, moved away or an agent of a run."""
        return bool(self.db.one("select 1 x from sessions where id=? and account=? and archived=0 and run=''", sid, account))

    def view(self, sid):
        return self.dress(self.db.one("select * from sessions where id=?", sid), self.db.totals(sid))

    def dress(self, row, totals):
        s = self.open.get(row["id"])
        row["status"] = s.status if s else "idle"
        row.pop("seed"), row.pop("fork_from"), row.pop("lanes"), row.pop("claude_id")
        row["cleared"] = bool(row["cleared"])
        row["fallback"] = json.loads(row["fallback"]) if row["fallback"] else None
        row["then"] = {k: v for k, v in s.then.items() if k != "go"} if s and s.then else None
        if not row.pop("summary") or row["summary_for"] != row["called"]:
            row["summary_at"] = 0                                    # none, or the chat went on since
        row["agents"] = len(s.agents) if s else 0
        row["plain"] = projects.is_plain(row["cwd"])
        row["totals"] = totals
        row["reviews"] = sum(c == row["id"] for c in self.runs.waits.values())     # plans of a red team or swarm that wait for the user
        row["queue"] = [{"id": x["id"], "text": x["text"][:2000], "images": len(x["images"]), "refs": len(x["refs"])}
                        for x in self.queue.get(row["id"], ())]
        return row

    def views(self):
        """The newest 200 of each account, so a busy one does not push out the chats of another. The agents of runs come on top: the
        page does not list them, but shows one that needs an answer."""
        spent, none = self.db.all_totals(), dict.fromkeys(("input", "output", "cache_read", "cache_write", "cost"), 0)
        return [self.dress(r, spent.get(r["id"], none)) for a in self.db.settings()["accounts"] for r in
                [*self.db.all("select * from sessions where archived=0 and run='' and account=? order by pinned desc, updated desc limit 200", a["id"]),
                 *self.db.all("select * from sessions where archived=0 and run<>'' and account=? order by updated desc limit 60", a["id"])]]

    def push_session(self, sid):
        if self.db.one("select 1 from sessions where id=?", sid):        # its program can end just after the chat was deleted
            self.hub.send(ch="row", row=self.view(sid))

    def tell(self, sid, kind, text):
        if kind == "done" and (self.db.one("select run from sessions where id=?", sid) or {}).get("run"):
            return                                                   # an agent of a run: the run itself says when it is done
        if kind == "done" and not self.hub.looking(sid):
            self.db.run("update sessions set unseen=1 where id=? and unseen=0", sid)
        self.notifier.tell(sid, kind, text)

    async def carry_on(self):
        """Autocontinue: chats that a plan limit stopped go on once it has lifted. Survives a restart, as the time is stored."""
        now = time.time()
        for row in self.db.all("select * from sessions where autocontinue=1 and archived=0 and limit_until>0 and limit_until<?", now - 30):
            s = self.get(row["id"])
            if s.status != "idle" or s.agents:
                continue
            full = [x for x in ((await self.limits.get(True)).get(row["account"] if row["provider"] == "claude" else providers.lane(row)) or {}).get("limits", []) if x["used"] >= 100] if self.limits else []
            if full:                                                 # another limit holds, such as the weekly one
                self.db.update(row["id"], limit_until=max((x["resets"] or 0 for x in full), default=0) or now + RECHECK)
                self.push_session(row["id"])
                continue
            if not s.go_on():
                self.db.update(row["id"], limit_until=0)              # nothing was cut off and nothing waits

    def summaries_due(self):
        now = time.time()
        rows = self.db.all("select * from sessions where archived=0 and run='' and provider!='local' and started=1 and context>=? and cached>?", saving.BIG, now - saving.LATEST)
        return [r["id"] for r in rows if saving.due(r, now) and self.db.get("summaries", r["account"]) and self.get(r["id"]).quiet]

    async def summarise(self):
        """One after the other. Each is looked at again when its turn comes, as the user may be back by then."""
        for sid in self.summaries_due():
            if sid in self.summaries_due():
                try:
                    await self.get(sid).summarise()
                except Exception as e:                               # the chat works without one
                    print(f"summary: {e!r}", flush=True)

    async def reap(self):
        """Close processes idle past the limit; the next message resumes them."""
        while True:
            await asyncio.sleep(60)
            try:
                await self.carry_on()
            except Exception as e:                                   # tried again in a minute
                print(f"autocontinue: {e!r}", flush=True)
            if not self.writing or self.writing.done():
                self.writing = asyncio.ensure_future(self.summarise())
            limit = 60 * (self.db.get("idle_minutes") or 20)
            for s in list(self.open.values()):
                if s.proc and s.proc.returncode is None and s.status == "idle" and not s.agents and time.time() - s.last > limit:
                    await s.stop()

    async def erase(self, sid):
        """Deletes a chat and what Parachute keeps of it. Usage rows stay, so totals stay true."""
        await self.get(sid).stop()
        self.open.pop(sid, None)
        row = self.db.one("select id, claude_id, cleared from sessions where id=?", sid)
        self.db.run("delete from events where sid in (?,?)", sid, "cleared:" + sid)
        self.db.run("delete from queue where sid=?", sid)
        self.queue.pop(sid, None)
        self.db.run("delete from sessions where id=?", sid)
        pictures.forget(sid)
        recall.forget(sid)
        shutil.rmtree(FORKS / str(uuid.UUID(sid)), ignore_errors=True)
        for x in transcripts(row):
            (KEPT / f"{uuid.UUID(x)}.jsonl").unlink(missing_ok=True)
        self.hub.send(ch="gone", sid=sid)
        self.owners.pop(sid, None)

    async def close(self):
        await self.runs.close()
        await asyncio.gather(*(s.stop() for s in self.open.values()), return_exceptions=True)
