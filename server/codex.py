"""ChatGPT, through `codex app-server`: OpenAI's own program for apps that build on Codex (checked against 0.167).

- One JSON message a line. `turn/start` begins a turn, `turn/steer` adds to it, notifications tell of its steps ("items").
- It runs commands in a sandbox where Windows has one set up, and asks for the rest: those requests are shown like Claude's.
- `account/read`, `account/rateLimits/read` and `model/list` cost no tokens.
"""
import asyncio
import json
import os
import re
import tomllib
from pathlib import Path

from .bridge import Bridge, command, edit, looks, under

NAME = "ChatGPT"
CLIENT = {"clientInfo": {"name": "parachute", "title": "Parachute", "version": "1"}, "capabilities": {"experimentalApi": True, "requestAttestation": False}}
# What may happen without asking. In "auto" Codex's own reviewer decides, as Claude's does there.
MODES = {"manual": ("untrusted", "user", "read-only"), "acceptEdits": ("untrusted", "user", "workspace-write"),
         "plan": ("untrusted", "user", "read-only"), "auto": ("on-request", "auto_review", "workspace-write")}
POLICY = {"read-only": {"type": "readOnly", "networkAccess": False},
          "workspace-write": {"type": "workspaceWrite", "writableRoots": [], "networkAccess": False, "excludeTmpdirEnvVar": False, "excludeSlashTmp": False}}
LEAN = ("--disable", "plugins", "--disable", "apps")           # about 4,000 tokens less at the start of a chat

# What could reach files or programs, for a chat without a folder. Editing files has no switch: the sandbox is read-only then, and `asked` says no.
LOCAL = ("shell_tool", "unified_exec", "view_image", "apps", "plugins", "browser_use", "browser_use_external", "in_app_browser", "computer_use")

# For an agent of a run that only reads. Codex asks about every command where Windows has no sandbox for it, and `asked` answers by `looks`, not the user.
# Policy "never" would not do: there it turns down every command, reading too.
READS = """You can read here, not change anything. Only plain reading commands within your folder run, without variables, brackets or scripts. For example: Get-Content -LiteralPath a.py; Get-ChildItem -Recurse; Select-String -Path a.py -Pattern 'x'; rg 'x'; git diff HEAD. Anything else is declined: then use a simpler command, and never answer without having read what you needed."""


def plain(env):
    """Launch flags that leave Codex nothing on this computer. Its MCP servers only stay off when each is named: `mcp_servers={}` changes nothing."""
    f = Path(env.get("CODEX_HOME") or os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    mine = tomllib.loads(f.read_text("utf-8-sig")).get("mcp_servers", {}) if f.is_file() else {}
    return [*(x for k in LOCAL for x in ("--disable", k)), *(x for k in mine for x in ("-c", f"mcp_servers.{k}.enabled=false"))]


def windows(r):
    """Plan limits as [{name, used, resets}], five-hour limit first."""
    out = []
    for k, s in (r.get("rateLimitsByLimitId") or {"": r.get("rateLimits") or {}}).items():
        for w in (s.get("primary"), s.get("secondary")):
            if w and w.get("usedPercent") is not None and not (k not in ("", "codex") and not w["usedPercent"]):
                m = w.get("windowDurationMins") or 0
                name = "5-hour" if m == 300 else "Weekly" if m == 10080 else f"{m // 1440}-day" if m >= 1440 else f"{m // 60}-hour" if m else "Limit"
                out.append({"name": name + (f", {s['limitName']}" if k not in ("", "codex") and s.get("limitName") else ""), "used": w["usedPercent"], "resets": w.get("resetsAt")})
    return out


def models(r):
    return [{"value": m["model"], "displayName": m["displayName"].replace("-", " ").replace("GPT ", "GPT-"), "description": m["description"],
             "supportedEffortLevels": [e["reasoningEffort"] for e in m["supportedReasoningEfforts"]], "effort": m["defaultReasoningEffort"], "default": m["isDefault"]}
            for m in r["data"] if not m.get("hidden")]


async def look(argv, env):
    """What an account may use, without a message: {signed_in, email, plan, limits, models}."""
    b = await Codex({"argv": argv, "env": env, "cwd": str(Path.home()), "model": "", "effort": "", "mode": "manual"}).spawn()
    try:
        await b.call("initialize", CLIENT, 20)
        b.put({"method": "initialized"})
        a = (await b.call("account/read", {}, 20)).get("account")
        if not a:
            return {"signed_in": False}
        lim, mod = await asyncio.gather(b.call("account/rateLimits/read", None, 20), b.call("model/list", {}, 20), return_exceptions=True)
        return {"signed_in": True, "email": a.get("email") or "", "plan": a.get("planType") or a["type"],
                "limits": windows(lim) if isinstance(lim, dict) else [], "models": models(mod) if isinstance(mod, dict) else []}
    finally:
        b.kill()


class Codex(Bridge):
    name = NAME

    def __init__(self, o):
        super().__init__(o)
        self.thread, self.turn, self.last, self.lims = o.get("thread"), "", {}, []
        self.kids = {}                          # thread of a subagent -> id of its step here
        self.skills = {}
        self.sides = {}                         # thread of a side question -> [its text, future]
        self.plan = None                        # a finished plan, held until the user has answered
        self.held = None                        # the end of the turn that made it

    async def open(self):
        await self.call("initialize", CLIENT)
        self.put({"method": "initialized"})
        if self.o.get("skills"):
            await self.call("skills/extraRoots/set", {"extraRoots": self.o["skills"]})
        policy, reviewer, box = self.allowed()
        start = {"model": self.model or None, "cwd": self.o["cwd"], "approvalPolicy": policy, "approvalsReviewer": reviewer, "sandbox": box,
                 "developerInstructions": "\n\n".join(x for x in (self.o.get("rules"), READS if self.o.get("reads") else "") if x) or None, "config": {"project_doc_fallback_filenames": ["CLAUDE.md"]}}
        if self.thread:
            try:
                await self.call("thread/resume", {"threadId": self.thread, "excludeTurns": True, **start})
            except RuntimeError:                # its record is gone, or nothing was ever said in it
                self.thread, self.pending = "", self.o["recall"]()
        if not self.thread:
            r = await self.call("thread/start", {**start, "dynamicTools": [{"type": "function", **{k: t[k] for k in ("name", "description", "inputSchema")}} for t in self.o["tools"]]})
            self.thread = r["thread"]["id"]
            self.out({"type": "system", "subtype": "thread", "id": self.thread})
        self.job(self.learn())
        return {}

    def allowed(self):
        return MODES["manual" if self.o.get("plain") or self.o.get("reads") else self.mode]         # "auto" would let its own reviewer say yes

    async def learn(self):
        try:
            r = await self.call("skills/list", {"cwds": [self.o["cwd"]]})
            self.skills = {s["name"].split(":")[-1]: s for e in r["data"] for s in e["skills"] if s["enabled"]}
        except (RuntimeError, OSError, asyncio.TimeoutError):
            pass

    def input(self, text, pics):
        out = []
        # "/name words" is how a skill is called in Parachute, whoever answers.
        if (m := re.search(r"(?:^|\n)/(?:[\w-]+:)?([\w-]+)(?=\s|$)", text)) and (s := self.skills.get(m[1])):
            out.append({"type": "skill", "name": s["name"], "path": s["path"]})
            text = text[:m.start()] + text[m.start():].replace(m[0].strip(), "$" + s["name"], 1)
        return [*out, {"type": "text", "text": text, "text_elements": []}, *({"type": "image", "url": f"data:{p['media_type']};base64,{p['data']}"} for p in pics)]

    async def prompt(self, text, pics):
        self.begin()
        if text.strip() == "/compact":
            self.out({"type": "system", "subtype": "status", "status": "compacting"})
            await self.call("thread/compact/start", {"threadId": self.thread})
            return
        policy, reviewer, box = self.allowed()
        o = {"threadId": self.thread, "input": self.input(text, pics), "approvalPolicy": policy, "approvalsReviewer": reviewer, "sandboxPolicy": POLICY[box], "summary": "auto",
             "collaborationMode": {"mode": "plan" if self.mode == "plan" else "default", "settings": {"model": self.model, "reasoning_effort": self.effort or None, "developer_instructions": None}}}
        r = await self.call("turn/start", {**o, **({"model": self.model} if self.model else {}), **({"effort": self.effort} if self.effort else {})})
        self.turn = r["turn"]["id"]

    async def steer(self, text, pics):
        if not self.turn:
            return False
        try:
            await self.call("turn/steer", {"threadId": self.thread, "expectedTurnId": self.turn, "input": self.input(text, pics)})
            return True
        except RuntimeError:                    # it ended just now
            return False

    async def interrupt(self):
        if self.held:
            self.settle()
        elif self.turn:
            await self.call("turn/interrupt", {"threadId": self.thread, "turnId": self.turn}, 8)

    async def more(self, k, r):
        if k == "get_usage":
            return {"windows": windows(await self.call("account/rateLimits/read", None, 10))}
        if k == "side_question":
            t = (await self.call("thread/fork", {"threadId": self.thread, "ephemeral": True, "excludeTurns": True, "sandbox": "read-only", "approvalPolicy": "never"}))["thread"]["id"]
            f = asyncio.get_running_loop().create_future()
            self.sides[t] = ["", f]
            try:
                await self.call("turn/start", {"threadId": t, "effort": "low", "input": [{"type": "text", "text": r["question"] + "\n\nAnswer from this conversation, without using tools.", "text_elements": []}]})
                return {"response": await asyncio.wait_for(f, 170)}
            finally:
                self.sides.pop(t, None)
        return await super().more(k, r)

    # ---- what it tells ----
    def told(self, k, p):
        t = p.get("threadId")
        if t in self.sides:
            return self.aside(self.sides[t], k, p)
        kid = self.kids.get(t)
        if t and t != self.thread and not kid:
            return
        if k == "turn/started" and not kid:
            self.turn = p["turn"]["id"]
            if not self.active:
                self.begin()
        elif k == "item/started":
            self.item(p["item"], kid)
        elif k == "item/completed":
            self.ended_item(p["item"], kid)
        elif k == "item/agentMessage/delta" and not kid:
            self.live(p["delta"])
        elif k == "item/reasoning/summaryTextDelta" and not kid:
            self.live(p["delta"], "thinking")
        elif k == "thread/tokenUsage/updated":
            u, win = p["tokenUsage"]["last"], p["tokenUsage"].get("modelContextWindow") or 0
            read, write = u["cachedInputTokens"], u.get("cacheWriteInputTokens") or 0
            self.spent(self.model or "chatgpt", u["inputTokens"] - read - write, read, write, u["outputTokens"], win)
            if not kid:
                self.last = {"context": u["totalTokens"], "window": win}
                self.out({"type": "system", "subtype": "usage", "context": u["totalTokens"], "window": win, "output": u["outputTokens"]})
        elif k == "account/rateLimits/updated":
            self.lims = windows(p) or self.lims
        elif k == "serverRequest/resolved":
            for rid in [r for r, a in self.asks.items() if a[0] == p["requestId"]]:
                self.asks.pop(rid)
                self.out({"type": "control_cancel_request", "request_id": rid})
        elif k == "turn/completed":
            if kid:
                self.out({"type": "system", "subtype": "task_notification", "task_id": t, "status": {"completed": "completed", "failed": "failed"}.get(p["turn"]["status"], "stopped")})
            else:
                self.turn = ""
                self.held = p["turn"]
                if not self.plan:
                    self.settle()

    def settle(self):
        """The end of a turn, told once nothing about it is open any more."""
        t, self.held, self.plan = self.held, None, None
        e = t.get("error") or {}
        if t["status"] != "failed":
            return self.finish(ms=t.get("durationMs"))
        limited = None
        if e.get("codexErrorInfo") == "usageLimitExceeded":
            limited = max((x["resets"] or 0 for x in self.lims if x["used"] >= 100), default=0)
        self.finish(error=e.get("message") or "ChatGPT stopped with an error.", ms=t.get("durationMs"), limited=limited)

    def aside(self, side, k, p):
        if k == "item/completed" and p["item"]["type"] == "agentMessage":
            side[0] = p["item"]["text"]
        elif k == "turn/completed" and not side[1].done():
            e = p["turn"].get("error")
            side[1].set_exception(RuntimeError(e["message"])) if e else side[1].set_result(side[0])

    def changes(self, i):
        for n, c in enumerate(i["changes"]):
            kind, p = c["kind"]["type"], c["path"]
            if kind == "add":
                yield f"{i['id']}:{n}", "Write", {"file_path": p, "content": c["diff"]}
            elif kind == "delete":
                yield f"{i['id']}:{n}", "Delete", {"file_path": p}
            else:
                old, new = edit(c["diff"])
                yield f"{i['id']}:{n}", "Edit", {"file_path": p, "old_string": old, "new_string": new}

    def item(self, i, kid):
        k = i["type"]
        self.items[i["id"]] = i
        if k == "agentMessage" and not kid and not i.get("questions"):
            self.start_live("text")
        elif k == "reasoning" and not kid:
            self.start_live("thinking")
        elif k == "commandExecution":
            name, cmd = command(i["command"])
            self.tool(i["id"], name, {"command": cmd}, kid)
        elif k == "fileChange":
            for x in self.changes(i):
                self.tool(*x, kid)
        elif k == "mcpToolCall":
            self.tool(i["id"], f"mcp__{i['server']}__{i['tool']}", i["arguments"] or {}, kid)
        elif k == "dynamicToolCall":
            self.tool(i["id"], f"mcp__parachute__{i['tool']}", i["arguments"] or {}, kid)
        elif k == "webSearch":
            self.tool(i["id"], "WebSearch", {"query": i.get("query") or ""}, kid)
        elif k == "imageView":
            self.tool(i["id"], "Read", {"file_path": i["path"]}, kid)

    def ended_item(self, i, kid):
        k, pid = i["type"], i["id"]
        if pid not in self.items and k in ("commandExecution", "fileChange", "mcpToolCall", "dynamicToolCall", "webSearch", "imageView"):
            self.item(i, kid)
        bad = i.get("status") in ("failed", "declined")
        if k == "agentMessage":
            if i.get("questions") and not kid and not self.o.get("run"):
                qs = [{"question": q.get("title") or q.get("question") or "", "header": "", "multiSelect": False,
                       "options": [o if isinstance(o, dict) else {"label": str(o), "description": ""} for o in q.get("options") or []]} for q in i["questions"]]
                self.tool(pid, "AskUserQuestion", {"questions": qs})
                self.done(pid)
                self.ask(None, "async_questions", qs, "AskUserQuestion", {"questions": qs}, later=True)
            else:
                self.text(i["text"], kid)
        elif k == "reasoning":
            self.text("\n\n".join(i["summary"]), kid, "thinking")
        elif k == "plan" and not kid:
            self.plan = i["text"]
            self.tool(pid, "ExitPlanMode", {"plan": i["text"]})
            self.done(pid)
            self.ask(None, "plan", {}, "ExitPlanMode", {"plan": i["text"]})
        elif k == "commandExecution":
            code = i.get("exitCode")
            self.done(pid, i.get("aggregatedOutput") or ("The user declined this." if i["status"] == "declined" else ""), bad or bool(code), kid)
        elif k == "fileChange":
            for x, *_ in self.changes(i):
                self.done(x, "Not applied." if bad else "", bad, kid)
        elif k == "mcpToolCall":
            r = i.get("result") or {}
            self.done(pid, (i.get("error") or {}).get("message") or "\n".join(c.get("text", "") for c in r.get("content") or [] if isinstance(c, dict)), bad, kid)
        elif k == "dynamicToolCall":
            self.done(pid, "\n".join(c.get("text", "") for c in i.get("contentItems") or []), not i.get("success", True), kid)
        elif k == "webSearch":
            self.done(pid, json.dumps(i["action"], ensure_ascii=False) if i.get("action") else "", False, kid)
        elif k == "imageView":
            self.done(pid, "", False, kid)
        elif k == "contextCompaction" and not kid:
            self.out({"type": "system", "subtype": "compact_boundary"})
        elif k == "collabAgentToolCall" and i["tool"] == "spawnAgent":
            for t in i["receiverThreadIds"]:
                self.agent(t, i.get("prompt") or "")
        elif k == "subAgentActivity" and i["kind"] == "started":
            self.agent(i["agentThreadId"], i["agentPath"])

    def agent(self, t, what):
        if t in self.kids or t == self.thread:
            return
        self.kids[t] = "agent-" + t
        name = re.sub(r"\s+", " ", what).strip()[:80] or "Agent"
        self.tool(self.kids[t], "Agent", {"description": name, "prompt": what})
        self.out({"type": "system", "subtype": "task_started", "task_type": "local_agent", "task_id": t, "tool_use_id": self.kids[t], "description": name})

    # ---- what it asks ----
    def asked(self, its, k, p):
        agent = p.get("threadId") if p.get("threadId") in self.kids else ""
        if k == "item/tool/call":
            if p["tool"] in {t["name"] for t in self.o["tools"]}:
                return self.own(its, p["tool"], p["arguments"] or {})
            return self.put({"id": its, "result": {"contentItems": [{"type": "inputText", "text": "There is no such tool."}], "success": False}})
        if self.o.get("reads") and k == "item/commandExecution/requestApproval" and looks(p.get("command"), self.o["cwd"]) \
                and under(p.get("cwd") or self.o["cwd"], self.o["cwd"]) and not p.get("networkApprovalContext") and not p.get("additionalPermissions"):
            return self.put({"id": its, "result": {"decision": "accept"}})
        if (self.o.get("plain") or self.o.get("reads")) and k in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval", "item/permissions/requestApproval"):
            return self.put({"id": its, "result": {"permissions": {}, "scope": "turn"} if "permissions" in k else {"decision": "decline"}})
        if k == "item/commandExecution/requestApproval":
            name, cmd = command(p.get("command"))
            net = p.get("networkApprovalContext")
            self.ask(its, "command", p, name, {"command": cmd or (f"Reach {net.get('host')}" if net else "")}, p.get("reason") or "",
                     [{"type": "addRules", "rules": [{"toolName": name, "ruleContent": cmd[:80]}]}] if cmd else [], agent)
        elif k == "item/fileChange/requestApproval":
            all_ = list(self.changes(self.items.get(p["itemId"]) or {"id": "", "changes": []}))
            if self.mode == "acceptEdits" and all_ and all(x[1] != "Delete" and self.inside(x[2]["file_path"]) for x in all_):
                return self.put({"id": its, "result": {"decision": "accept"}})
            name, inp = all_[0][1:] if len(all_) == 1 else ("Edit", {"changes": [x[2] for x in all_]})
            self.ask(its, "file", p, name, inp, p.get("reason") or "", [{"type": "setMode", "mode": "acceptEdits"}], agent)
        elif k == "item/permissions/requestApproval":
            self.ask(its, "permissions", p, "More access", p["permissions"], p.get("reason") or "", None, agent)
        elif k == "item/tool/requestUserInput":
            self.ask(its, "questions", p, "AskUserQuestion", {"questions": [
                {"question": q["question"], "header": q["header"], "multiSelect": False,
                 "options": [{"label": o["label"], "description": o.get("description", "")} for o in q.get("options") or []]} for q in p["questions"]]}, "", None, agent)
        elif k == "mcpServer/elicitation/request":
            self.ask(its, "elicit", p, f"mcp__{p['serverName']}__request", {"message": p.get("message") or p.get("title") or "", **({"url": p["url"]} if p.get("url") else {})}, "", None, agent)
        else:
            self.put({"id": its, "error": {"code": -32601, "message": "Not supported by Parachute"}})

    def inside(self, path):
        """In the chat's folders, and not a file that decides what programs may do there."""
        roots = [self.o["cwd"], *self.o.get("folders", ())]
        p = os.path.normcase(os.path.realpath(os.path.join(self.o["cwd"], path)))
        return not re.search(r"[\\/]\.(git|claude|codex|agents|vscode|githooks)([\\/]|$)", p, re.I) and any(p.startswith(os.path.normcase(os.path.realpath(r)).rstrip("\\/") + os.sep) for r in roots)

    def answer(self, its, kind, p, r):
        ok = r.get("behavior") == "allow"
        why = r.get("message") or ""
        if kind == "window":
            c = r["mcp_response"]["result"]
            return self.put({"id": its, "result": {"contentItems": [{"type": "inputText", "text": x["text"]} for x in c["content"]], "success": not c.get("isError")}})
        if kind == "plan":
            return self.job(self.planned(ok, why))
        if kind == "async_questions":
            if not ok and why:
                self.job(self.steer(why, ()))
            return
        always = r.get("updatedPermissions")
        if kind in ("command", "file"):
            if ok and always and kind == "file":
                self.mode = "acceptEdits"
                self.out({"type": "system", "subtype": "mode", "mode": self.mode})
            res = {"decision": "acceptForSession" if ok and always else "accept" if ok else "decline"}
        elif kind == "permissions":
            res = {"permissions": p["permissions"] if ok else {}, "scope": "turn"}
        elif kind == "questions":
            got = (r.get("updatedInput") or {}).get("answers") or {}
            res = {"answers": {q["id"]: {"answers": [str(got[q["question"]])] if ok and q["question"] in got else []} for q in p["questions"]}}
        else:
            res = {"action": "accept" if ok else "decline", "content": {} if ok else None, "_meta": None}
        self.put({"id": its, "result": res})
        if not ok and why and not why.startswith("The user declined this."):
            self.job(self.steer(why, ()))

    async def planned(self, ok, why):
        """After a plan: build it, change it, or leave it."""
        for _ in range(100):                    # the turn that made it is about to end
            if self.held:
                break
            await asyncio.sleep(0.05)
        self.plan = self.held = None
        if ok:
            self.mode = "manual"
            self.out({"type": "system", "subtype": "mode", "mode": self.mode})
        self.kept = self.usage                  # one turn for the chat, so its usage is counted together
        try:
            await self.prompt("Implement the plan." if ok else why or "Keep planning.", ())
        except Exception as e:
            self.finish(error=str(e))
