"""Gemini, through `agy acp`: Google's Antigravity CLI over the Agent Client Protocol (handshake checked against 1.6.7).

Google's terms allow another interface around the unmodified program with the user's own sign-in, and not the use of that sign-in
outside of it. So Parachute only ever starts the program: it never reads or passes on a token.
What Google does not document is read tolerantly here: token usage of a turn, `agy usage --json`, and how a limit is reported.
"""
import asyncio
import json
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

from .bridge import Bridge
from .config import NO_WINDOW, child_env
from .skills import front

NAME = "Gemini"
CLIENT = {"protocolVersion": 1, "clientInfo": {"name": "parachute", "title": "Parachute", "version": "1"},
          "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}}
MODES = {"manual": "default", "acceptEdits": "accept-edits", "plan": "plan", "auto": "auto"}
LIMIT = re.compile(r"quota|usage limit|rate.?limit|resource.?exhausted|\b429\b", re.I)
SPENT = re.compile(r"(?:^|\n)[ \t]*\u26a0\ufe0f?[^\n]*\b(?:quota|limit) reached\b[^\n]*\s*\Z", re.I)     # 1.6.7 ends a reply with this line, and reports no error
EFFORTS = {"none": "none", "low": "low", "medium": "medium", "high": "high", "extra": "xhigh", "xhigh": "xhigh", "extra high": "xhigh", "max": "max"}


async def _run(argv, env, timeout=25):
    p = await asyncio.create_subprocess_exec(*argv, env={**child_env(), **env}, cwd=str(Path.home()), stdin=asyncio.subprocess.DEVNULL,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, creationflags=NO_WINDOW)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise
    return p.returncode, out.decode("utf-8", "replace")


def quota(x, name="", group=""):
    """Every {remaining_fraction, reset_time} in an answer, whatever it is nested in, as [{name, used, resets}].
    Google also sells other makers' models, with limits of their own under the same names: those say whose they are, once used."""
    if isinstance(x, list):
        return [r for y in x for r in quota(y, name, group)]
    if not isinstance(x, dict):
        return []
    k = {re.sub(r"[^a-z]", "", a.lower()): v for a, v in x.items()}
    if isinstance(k.get("buckets"), list) and not re.search("gemini", str(k.get("name")), re.I):
        group = re.sub(r"\s*models$", "", str(k.get("name") or ""), flags=re.I)
    name = next((str(k[a]) for a in ("displayname", "groupname", "name", "window", "label", "bucketid", "modelid") if isinstance(k.get(a), str) and k[a]), name)
    left = k.get("remainingfraction")
    if not isinstance(left, (int, float)):
        return [r for y in x.values() for r in quota(y, name, group)]
    if group and left >= 1:
        return []
    at = k.get("resettime")
    try:
        at = datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() if isinstance(at, str) else at
    except ValueError:
        at = None
    short = "5-hour" if re.search(r"\b5.?h|five|session", name, re.I) else "Weekly" if re.search(r"week|7.?d", name, re.I) else name or "Limit"
    return [{"name": f"{short}, {group}" if group else short, "used": round(100 * (1 - left), 1), "resets": at}]


def grouped(rows):
    """Models from (id, name) pairs. Google lists one for each effort, "x-high" as "X (High)"; a chat takes x and the effort apart."""
    out = {}
    for v, n in rows:
        m = re.fullmatch(r"(.+) \((.+)\)", n)
        base, _, tail = v.rpartition("-")
        effort = EFFORTS.get(m[2].lower()) if m and base else None
        if effort and EFFORTS.get(tail) == effort:
            v, n = base, m[1]
        else:
            effort = None
        x = out.setdefault(v, {"value": v, "displayName": n, "description": "", "supportedEffortLevels": [], "default": not out})
        if effort:
            x.setdefault("effort", effort)                      # the first one listed is its own default
            x["supportedEffortLevels"] = sorted({*x["supportedEffortLevels"], effort}, key=[*EFFORTS.values()].index)
    return [*out.values()]


def models(text):
    return grouped((m[1], m[2]) for line in text.splitlines() if (m := re.match(r"\s*[*•]?\s*([a-z0-9][\w.\-]+)(?:\s{2,}|\t)(.+?)\s*$", line)))


PLANS = {}              # email -> the plan's name, asked once a run


async def plan(argv, env):
    """The name of the plan, which Google tells only to a chat. So one is opened, without a message, and deleted again."""
    b = await Gemini({"argv": argv, "env": env, "cwd": tempfile.gettempdir(), "model": "", "effort": "", "mode": "manual"}).spawn()
    sid = ""
    try:
        await b.call("initialize", CLIENT, 8)
        r = await b.call("session/new", {"cwd": tempfile.gettempdir(), "mcpServers": []}, 8)
        sid = r["sessionId"]
        await b.call("session/close", {"sessionId": sid}, 2)
    finally:
        b.kill()
        if re.fullmatch(r"[\w-]{8,}", sid):
            await _run([argv[0], "conversations", "clean", "--yes", sid], env, 5)
    return str((((r.get("_meta") or {}).get("antigravity") or {}).get("tier") or {}).get("name") or "")


async def look(argv, env):
    exe = argv[0]
    code, said = await _run([exe, "login", "--status"], env)
    if code:
        return {"signed_in": False}
    email = (re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", said) or [""])[0]
    names, use, tier = await asyncio.gather(_run([exe, "models"], env), _run([exe, "usage", "--json"], env),
                                            plan(argv, env) if email not in PLANS else asyncio.sleep(0, PLANS[email]), return_exceptions=True)
    if isinstance(tier, str) and tier:
        PLANS[email] = tier
    try:
        lim = quota(json.loads(use[1]))
    except (TypeError, ValueError):
        lim = []
    return {"signed_in": True, "email": email, "plan": PLANS.get(email, ""), "limits": lim, "models": models(names[1]) if isinstance(names, tuple) else []}


def count(u, *names):
    k = {re.sub(r"[^a-z]", "", a.lower()): v for a, v in (u or {}).items()}
    return next((k[n] for n in names if isinstance(k.get(n), (int, float))), 0)


def lifts(s):
    """When a limit ends, from "Resets in 4h11m30s", or 0."""
    m = re.search(r"resets in ((?:\d+[dhms]\s*)+)", s, re.I)
    return time.time() + sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[u] for n, u in re.findall(r"(\d+)([dhms])", m[1].lower())) if m else 0


class Gemini(Bridge):
    name = NAME

    def __init__(self, o):
        super().__init__(o)
        self.sid, self.last, self.options = o.get("thread"), {}, {}
        self.saying, self.kind = "", ""         # the message being written
        self.sides = {}
        self.fresh = self.listed = False

    def trouble(self, e):
        s = super().trouble(e)
        return "Gemini is not signed in. Sign in under Settings, Accounts." if e.get("code") == -32000 else s

    async def open(self):
        await self.call("initialize", CLIENT)
        self.where = {"cwd": self.o["cwd"], "mcpServers": [{"type": "http", "name": "parachute", "url": self.o["mcp"], "headers": []}],
                      "additionalDirectories": self.o.get("folders") or []}
        r = None
        if self.sid:
            try:
                r = await self.call("session/resume", {"sessionId": self.sid, **self.where})
            except RuntimeError as e:
                if "signed in" in str(e):
                    raise
                self.sid, self.pending = "", self.o["recall"]()
        if r is None:
            r = await self.call("session/new", self.where)
            self.sid, self.fresh = r["sessionId"], True
            self.out({"type": "system", "subtype": "thread", "id": self.sid})
        self.learn(r)
        for k in ("model", "effort", "mode"):
            await self.choose(k)
        return {}

    def learn(self, r):
        for o in r.get("configOptions") or []:
            flat = [y for x in o.get("options") or [] for y in (x.get("options") or [x])]
            self.options[o.get("category") or o["id"]] = {"id": o["id"], "now": o.get("currentValue"), "values": [(y["value"], y.get("name") or y["value"]) for y in flat]}
        if all_ := (r.get("models") or {}).get("availableModels"):       # with the efforts of each, so what follows adds nothing
            self.listed = True
            self.out({"type": "system", "subtype": "models", "models": grouped((x["modelId"], x.get("name") or x["modelId"]) for x in all_)})
        elif (m := self.options.get("model")) and not self.listed:
            effort = [e for v, n in self.options.get("thought_level", {}).get("values", []) if (e := EFFORTS.get(str(n).lower()) or EFFORTS.get(str(v).lower()))]
            self.out({"type": "system", "subtype": "models", "models": [{"value": v, "displayName": n, "description": "", "default": v == m["now"],
                                                                         "supportedEffortLevels": effort if v == m["now"] else []} for v, n in m["values"]]})

    async def choose(self, k):
        """Sets one option, if this version offers it and the value."""
        o = self.options.get({"effort": "thought_level"}.get(k, k))
        want = {"model": self.model, "effort": self.effort, "mode": MODES[self.mode]}[k]
        if not o or not want:
            return
        v = next((v for v, n in o["values"] if want in (v, EFFORTS.get(str(v).lower()), EFFORTS.get(str(n).lower())) or k == "model" and want == n), None)
        if v is not None and v != o["now"]:
            self.learn(await self.call("session/set_config_option", {"sessionId": self.sid, "configId": o["id"], "value": v}))
            o["now"] = v

    async def changed(self, k):
        await self.choose({"set_model": "model", "set_permission_mode": "mode"}.get(k, "effort"))

    def skills(self):
        out = {}
        for root in self.o.get("skills") or []:
            for f in Path(root).glob("*/SKILL.md"):
                md = front(f.read_text("utf-8", "replace"))
                out[f.parent.name] = out[md.get("name") or f.parent.name] = (f, md.get("description", ""))
        return out

    def preface(self):
        """What Claude and ChatGPT are given as instructions. This protocol has no documented place for it here, so it goes with the first message."""
        say, seen = [self.o.get("rules") or ""], set()
        md = Path(self.o["cwd"]) / "CLAUDE.md"
        if md.is_file() and md.stat().st_size and not (md.parent / "AGENTS.md").exists():
            say.append(f"The project's instructions, from {md}:\n{md.read_text('utf-8', 'replace')[:30000]}")
        if sk := self.skills():
            say.append("Skills: instructions in files. When a task matches one, read its file first and follow it.\n" + "\n".join(
                f"- {f.parent.name}: {about[:200]} ({f})" for f, about in sk.values() if not (f in seen or seen.add(f))))
        text = "\n\n".join(x for x in say if x)
        return f"<instructions>\n{text}\n</instructions>\n\n" if text else ""

    async def prompt(self, text, pics):
        self.begin()
        if (m := re.search(r"(?:^|\n)/(?:[\w-]+:)?([\w-]+)(?=\s|$)", text)) and (s := self.skills().get(m[1])):
            text = text[:m.start()] + f"\nUse the skill {m[1]}: read {s[0]} first and follow it." + text[m.end():]
        if self.fresh:
            text, self.fresh = self.preface() + text, False
        try:
            r = await self.call("session/prompt", {"sessionId": self.sid, "prompt": [
                {"type": "text", "text": text}, *({"type": "image", "mimeType": p["media_type"], "data": p["data"]} for p in pics)]}, timeout=None)
        except (RuntimeError, ConnectionError) as e:
            self.flush()
            return self.finish(error=str(e), limited=lifts(str(e)) if LIMIT.search(str(e)) else None)
        spent = SPENT.search(self.saying) if self.kind == "text" else None
        if spent:                               # told as the error it is, so that the chat waits or goes on elsewhere
            self.saying = self.saying[:spent.start()]
        self.flush()
        meta = r.get("_meta") or {}
        u = r.get("usage") or (meta.get("antigravity") or {}).get("turnUsage") or meta.get("turnUsage") or {}
        read = count(u, "cachereadtokens", "cachedreadtokens", "cachedinputtokens", "cachedcontenttokencount")
        # Antigravity's input leaves out what came from the cache, and its output has the thinking in it (checked against its own
        # records). Google's API counts the other way round in both.
        self.spent(self.model or "gemini", count(u, "inputtokens") or count(u, "prompttokencount") - read, read, 0,
                   count(u, "outputtokens") or count(u, "candidatestokencount") + count(u, "thoughtstokencount"), self.last.get("window", 0))
        why = {"refusal": "Gemini declined to answer this.", "max_tokens": "The reply reached the length limit."}.get(r.get("stopReason"), "")
        self.finish(error=spent[0].strip() if spent else why, limited=lifts(spent[0]) if spent else None)

    async def steer(self, text, pics):
        """The protocol has no way to add to a turn, so it follows as the next one."""
        while self.active:
            await asyncio.sleep(0.2)
        return False

    async def interrupt(self):
        for rid, (its, kind, p) in list(self.asks.items()):
            if kind == "permission":
                self.asks.pop(rid)
                self.put({"id": its, "result": {"outcome": {"outcome": "cancelled"}}})
        self.put({"method": "session/cancel", "params": {"sessionId": self.sid}})

    async def more(self, k, r):
        if k == "get_usage":
            return {"windows": quota(json.loads((await _run([self.o["argv"][0], "usage", "--json"], self.o.get("env", {}), 9))[1] or "{}"))}
        if k == "side_question":
            t = (await self.call("session/fork", {"sessionId": self.sid, **self.where, "mcpServers": []}))["sessionId"]
            self.sides[t] = ""
            try:
                await self.call("session/prompt", {"sessionId": t, "prompt": [{"type": "text", "text": r["question"] + "\n\nAnswer from this conversation, without using tools."}]}, 170)
                return {"response": self.sides[t]}
            finally:
                self.sides.pop(t, None)
        return await super().more(k, r)

    # ---- what it tells ----
    def flush(self):
        s, k, self.saying, self.kind = self.saying, self.kind, "", ""
        self.text(s, None, "text" if k == "text" else "thinking")

    def told(self, k, p):
        if k != "session/update":
            return
        u, t = p["update"], p.get("sessionId")
        what = u["sessionUpdate"]
        if t in self.sides:
            if what == "agent_message_chunk":
                self.sides[t] += u["content"].get("text", "")
            return
        if t != self.sid:
            return
        if what in ("agent_message_chunk", "agent_thought_chunk"):
            kind = "text" if what == "agent_message_chunk" else "thinking"
            if kind != self.kind:
                self.flush()
                self.kind = kind
                self.start_live(kind)
            s = u["content"].get("text", "")
            self.saying += s
            self.live(s, kind)
        elif what in ("tool_call", "tool_call_update"):
            self.flush()
            self.step(u)
        elif what == "usage_update":
            self.last = {"context": u.get("used") or 0, "window": u.get("size") or 0}
            self.out({"type": "system", "subtype": "usage", "context": self.last["context"], "window": self.last["window"], "output": 0})
        elif what == "config_option_update":
            self.learn(u)

    def shown(self, i):
        """(name, input) of a step, as Claude's tools have them."""
        raw = i.get("rawInput") if isinstance(i.get("rawInput"), dict) else {}
        diff = next((c for c in i.get("content") or [] if c.get("type") == "diff"), None)
        path = (diff or {}).get("path") or next((x["path"] for x in i.get("locations") or []), "")
        if diff:
            return ("Edit", {"file_path": path, "old_string": diff["oldText"], "new_string": diff.get("newText") or ""}) if diff.get("oldText") is not None else \
                ("Write", {"file_path": path, "content": diff.get("newText") or ""})
        title, kind = i.get("title") or i.get("name") or "Step", i.get("kind")
        if kind == "execute":
            cmd = next((v for k, v in raw.items() if re.sub(r"[^a-z]", "", k.lower()) in ("command", "commandline", "cmd") and isinstance(v, str)), title)
            return "PowerShell", {"command": cmd}
        if kind == "read" and path:
            return "Read", {"file_path": path}
        return {"search": "Search", "fetch": "WebFetch", "delete": "Delete", "move": "Move"}.get(kind, i.get("name") or "Step"), {"description": title, **raw}

    def step(self, u):
        i = self.items.setdefault(u["toolCallId"], {})
        i.update({k: v for k, v in u.items() if v is not None})
        status = i.get("status") or "pending"
        if not i.get("told") and (status != "pending" or i.get("content") or i.get("rawInput")):
            i["told"] = True
            self.tool(u["toolCallId"], *self.shown(i))
        if status in ("completed", "failed") and not i.get("over"):
            i["over"] = True
            text = "\n".join(c["content"].get("text", "") for c in i.get("content") or [] if c.get("type") == "content")
            raw = i.get("rawOutput")
            self.done(u["toolCallId"], text or (raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False) if raw else ""), status == "failed")

    # ---- what it asks ----
    def asked(self, its, k, p):
        if k != "session/request_permission":
            return self.put({"id": its, "error": {"code": -32601, "message": "Not supported by Parachute"}})
        if p.get("sessionId") in self.sides:
            return self.answer(its, "permission", p, {})
        self.flush()
        u = p["toolCall"]
        i = {**self.items.get(u["toolCallId"], {}), **{a: b for a, b in u.items() if b is not None}}
        name, inp = self.shown(i)
        if self.o.get("reads"):                     # an agent of a run that only reads
            return self.answer(its, "permission", p, {"behavior": "allow"} if name in ("Read", "Search") else {})
        always = any(o["kind"] == "allow_always" for o in p["options"])
        self.ask(its, "permission", p, name, inp, "", [{"type": "addRules", "rules": [{"toolName": name}]}] if always else [])

    def answer(self, its, kind, p, r):
        ok = r.get("behavior") == "allow"
        order = (["allow_always", "allow_once"] if r.get("updatedPermissions") else ["allow_once", "allow_always"]) if ok else ["reject_once", "reject_always"]
        pick = next((o["optionId"] for k in order for o in p["options"] if o["kind"] == k), None)
        self.put({"id": its, "result": {"outcome": {"outcome": "selected", "optionId": pick} if pick else {"outcome": "cancelled"}}})
        why = r.get("message") or ""
        if not ok and why and not why.startswith("The user declined this."):
            self.job(self.said(why))
