"""Runs: several chats that work on one task under an overseer. A red team argues it from two sides before a jury; a swarm builds
it several times and keeps the best version.

Each agent is an ordinary chat of Parachute (`sessions.run` names its run), so it can be with any provider, opened, written to,
and asked for permission like every other. The order of things is plain code: `red` and `swarm` below. Each answer is kept
under a key, so a run that was paused, hit a limit or lost the server goes on from there: the code runs again and finds what is
done (`Run.ask`, `Run.once`). Nothing that costs much starts before the user has seen the plan and pressed Start, and the
commands that check a version are run only because the user saw them there.

What the agents are told is in briefs.py, their copies of the folder in copies.py.
"""
import asyncio
import contextvars
import json
import os
import re
import time
import uuid
from collections import Counter
from pathlib import Path

from . import ask, briefs, copies, projects, recall
from .config import NAMES, RUNS

KINDS = {"redteam": "Red team", "swarm": "Swarm"}
NAME = "team_run"
FULL = "mcp__parachute__" + NAME
TOOL = {
    "name": NAME,
    "description": "Asks the user whether to run this task as a red team or a swarm, in chats of their own. redteam: two agents argue a plan, design, claim or piece of code "
                   "from opposite sides and a jury rules. swarm: several agents each build the same thing in private copies and the best version is picked. "
                   "Suggest one only when it is clearly worth several times the cost: a decision that is costly to get wrong, or work with several good designs. "
                   "At most once per task, never for small or step-by-step work. If they agree, Parachute runs it and the result arrives here later as a message: end your turn.",
    "inputSchema": {"type": "object", "required": ["kind", "task", "why"], "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "task": {"type": "string", "description": "complete in itself: the agents do not see this chat"},
        "why": {"type": "string", "description": "one sentence for the user: what it gains here"},
        "folder": {"type": "string", "description": "the one it is about. Default: this chat's"}}},
    "_meta": {"anthropic/alwaysLoad": True},
}
# What an agent with Claude may use. Connectors and questions to the user are left out: nobody sits there, and a start costs less.
TOOLS = {"read": "Read,Glob,Grep", "look": "Read,Glob,Grep,WebSearch,WebFetch", "work": "Bash,Read,Edit,Write,Glob,Grep,WebSearch,WebFetch,NotebookEdit,Skill"}
WRITES = ("Edit", "Write", "MultiEdit", "NotebookEdit")
DEFAULTS = {"redteam": {"rounds": 2, "jury": "fresh", "budget": 600_000, "monitor": True, "watch": "", "mode": ""},
            "swarm": {"builders": 3, "fixes": 1, "checker": True, "budget": 1_500_000, "monitor": True, "watch": "", "mode": ""}}
BOUNDS = {"rounds": (1, 4), "builders": (2, 5), "fixes": (0, 3), "budget": (50_000, 20_000_000)}
OVER = ("done", "stopped")
TICK = 1.0                                           # seconds between looks at the agents
STILL = 120                                          # seconds without a sign of an agent before the page says so
SAME, LATELY, SILENT, LOOK = 5, 12, 600, 180         # calls alike, among the last, seconds without a sign, seconds between looks the user asked for


class Halt(Exception):
    """The run cannot go on by itself. It pauses, says why, and can be resumed."""
    cause = "failed"


class Full(Halt):
    """A usage limit, which lifts by itself."""
    cause = "limit"


class Lost(Exception):
    """One agent gave up, failed or was stopped. Others may do without it."""


def spent(t):
    """Tokens that count: what was read from a cache is left out."""
    return t["input"] + t["output"] + t["cache_write"]


class Run:
    def __init__(self, mgr, row):
        self.m, self.id, self.chat, self.kind = mgr, row["id"], row["chat"], row["kind"]
        self.b = json.loads(row["body"])
        self.task = self.eye = None
        self.seen = {}                               # agent -> what the monitor has read: {seq, calls, at, looked, new}
        self.live = {}                               # agent -> {tokens, now}
        self.due = None                              # a picture of it that is about to be sent

    # ---- keeping and showing ----
    def save(self):
        self.b["updated"] = time.time()
        if self.m.runs.wait(self):
            self.m.push_session(self.chat)           # the sidebar marks a chat whose plan waits for the user
        self.m.db.run("update runs set body=? where id=?", json.dumps(self.b, ensure_ascii=False), self.id)
        self.due = self.due or asyncio.get_running_loop().call_later(.15, self.tell)      # several changes at once make one message

    def tell(self, **msg):
        """To the windows of its account."""
        if not msg:
            self.due, msg = None, {"ch": "run", "run": self.view()}
        self.m.hub.send(None if self.m.owner(self.chat) else "", sid=self.chat, **msg)

    def view(self):
        b = {k: v for k, v in self.b.items() if k not in ("done", "asked", "context", "rules", "git")}
        return {**b, "id": self.id, "chat": self.chat, "kind": self.kind, "live": self.live, "private": bool((self.b.get("git") or {}).get("private")),
                "versions": {n: {k: v for k, v in x.items() if k != "shown"} for n, x in self.b.get("versions", {}).items()}}

    def log(self, text, who="", level=""):
        self.b["log"] = [*self.b["log"], {"ts": time.time(), "text": text, "who": who, "level": level}][-300:]

    def pass_(self, src, dst, kind, text=""):
        """Something went from one to another: what the map draws."""
        self.b["sent"].append({"from": src, "to": dst, "kind": kind, "ts": time.time(), "text": text[:4000]})

    # ---- agents ----
    def agent(self, name, role, tools, cwd, col, cast=None, job=""):
        """The agent of that name, made the first time."""
        b = self.b
        if name in b["agents"]:
            return b["agents"][name]
        chat = self.m.db.one("select * from sessions where id=?", self.chat) or {}
        c = {**{k: b["base"][k] for k in ("provider", "model", "effort", "login")}, **(cast or b["cast"].get(name) or {})}
        mode = b["options"]["mode"] or b["base"]["mode"]
        mode = "manual" if tools != "work" else mode if mode in ("auto", "acceptEdits") else "acceptEdits"     # its copy is its own
        opts = {k: c[k] for k in ("provider", "model", "effort", "login") if c.get(k)}
        row = self.m.create(cwd, b["account"], f"{b['title']}: {name}"[:120], run=self.id, mode=mode, lean=True, reach="off",
                            autocontinue=bool(chat.get("autocontinue")), **opts)
        a = b["agents"][name] = {"name": name, "role": role, "tools": tools, "sid": row["id"], "provider": row["provider"], "model": row["model"], "col": col, "job": job,
                                 "status": "waiting", "start": None, "end": None, "tokens": 0, "nudges": 0, "error": ""}
        self.save()
        return a

    def session(self, a):
        return self.m.get(a["sid"])

    async def ask(self, key, a, text, read=None, by="the overseer"):
        """Puts something to an agent and returns what it answers, read by `read`. Done once for each key."""
        b = self.b
        if key in b["done"]:
            return b["done"][key]
        if a["status"] == "stopped":
            raise Lost(a["error"])
        last = lambda: self.m.db.one("select coalesce(max(seq),0) n from events where sid=?", a["sid"])["n"]
        if key not in b["asked"]:
            b["asked"][key], say = last(), text
        else:                                        # it was asked before the run stopped
            say = "" if self.answer(a, b["asked"][key])[1] else briefs.GO_ON if last() > b["asked"][key] else text
        a.update(status="working", start=a["start"] or time.time(), end=None, error="")
        self.save()
        for n in range(3):
            if say:
                await self.turn(a, say, by)
            said, _ = self.answer(a, b["asked"][key])
            try:
                out = read("\n\n".join(said)) if read else said[-1]
                break
            except ValueError as e:
                if n == 2:
                    a.update(status="failed", end=time.time(), error=f"Its answer could not be read: {e}.")
                    raise Lost(a["error"]) from e
                say, by = f"Parachute could not read your answer: {e}. Reply again with the whole JSON block in the form you were given, and nothing else.", "Parachute"
        b["done"][key] = out
        a.update(status="done", end=time.time(), tokens=self.tokens(a))
        self.save()
        return out

    def answer(self, a, after):
        """(the messages of its last turn after an event, whether that turn ended well)."""
        evs = [e for e in self.m.db.events(a["sid"], limit=5000, kinds=("user", "text", "result")) if e["seq"] > after]
        turn = max((n for n, e in enumerate(evs) if e["t"] == "user" and not e.get("ahead")), default=0)
        text = [e["text"] for e in evs[turn:] if e["t"] == "text"]
        ended = [e for e in evs[turn:] if e["t"] == "result"]
        return text, bool(text and ended and not ended[-1].get("error"))

    async def turn(self, a, text, by):
        """One prompt, until the agent and all it started are at rest."""
        s, after = self.session(a), self.m.db.one("select coalesce(max(seq),0) n from events where sid=?", a["sid"])["n"]
        await s.send(text, auto=True, by=by, now=True)
        calm = 0
        while calm < 2:                              # between an agent of its own ending and the turn that follows lies a moment
            await asyncio.sleep(TICK / 2)
            if a["status"] == "stopped":
                raise Lost(a["error"] or "It was stopped.")
            row = s.row
            if not row:
                raise Lost("Its chat was deleted.")
            if row["limit_until"] and row["autocontinue"]:
                a["status"], calm = "limit", 0       # Autocontinue wakes it
                continue
            if a["status"] == "limit":
                a["status"] = "working"
                self.save()
            calm = calm + 1 if s.quiet else 0
        row = s.row
        if row["limit_until"]:
            raise Full(f"{NAMES[row['provider']]} reached a usage limit. Resume once it has lifted.")
        if not self.answer(a, after)[1]:
            evs = [e for e in self.m.db.events(a["sid"], limit=200, kinds=("notice", "result")) if e["seq"] > after and (e.get("level") == "error" or e.get("error"))]
            why = (evs[-1]["text"] if evs else "") or "It ended without an answer."
            a.update(status="failed", end=time.time(), error=why[:600])
            self.save()
            raise Lost(why[:600])

    async def once(self, key, go):
        """Work of Parachute itself, done once."""
        if key not in self.b["done"]:
            self.b["done"][key] = await go()
            self.save()
        return self.b["done"][key]

    async def every(self, jobs, need, what):
        """All of these at the same time. Those that were lost come back as None; fewer than `need` left stops the run."""
        out = await asyncio.gather(*jobs, return_exceptions=True)
        for x in out:
            if isinstance(x, BaseException) and not isinstance(x, Lost):
                raise x
        lost = [x for x in out if isinstance(x, Lost)]
        if len(out) - len(lost) < need:
            raise Halt(f"{what}: {lost[0]}" if lost else what)
        return [None if isinstance(x, Lost) else x for x in out]

    # ---- running ----
    def go(self):
        """Starts or goes on. Without the context of the request that asked, which may be a phone's."""
        if self.task and not self.task.done():
            return
        self.b.update(state="working", why="", cause="")
        self.save()
        self.task = asyncio.create_task(self.work(), context=contextvars.Context())
        self.eye = asyncio.create_task(self.watch(), context=contextvars.Context())

    async def work(self):
        try:
            await (red if self.kind == "redteam" else swarm)(self)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            lost = isinstance(e, (Halt, Lost, ValueError, RuntimeError, OSError))
            await self.rest("paused", str(e) if lost else f"Something went wrong: {e!r}", getattr(e, "cause", "failed"))
            self.m.tell(self.chat, "ask", f"{KINDS[self.kind]} paused: {self.b['why']}"[:200])
        finally:
            self.close_eye()

    def close_eye(self):
        eye, self.eye = self.eye, None
        if eye and eye is not asyncio.current_task():
            eye.cancel()

    async def rest(self, state, why="", cause="user"):
        """Ends the work for now. What agents were in the middle of stays in their chats. `cause`: user, budget, limit, restart or failed."""
        self.b.update(state=state, why=why, cause=cause)
        for a in self.b["agents"].values():
            if a["status"] in ("working", "limit"):
                a.update(status="waiting", tokens=self.tokens(a))
                await self.session(a).interrupt()
        if why:
            self.log(why, level="warn")
        self.live = {}
        self.save()

    async def pause(self, state="paused", why="Paused by you.", cause="user"):
        self.close_eye()
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.wait([self.task])
        await self.rest(state, why, cause)

    def gate(self, text):
        """The plan waits for the user."""
        self.b.update(state="review")
        self.save()
        self.m.tell(self.chat, "ask", text)

    def finish(self, report, line):
        b = self.b
        b.update(state="done", report=report, ended=time.time())
        self.log("Finished.")
        self.live = {}
        self.save()
        for a in b["agents"].values():               # a message starts one again
            if a["sid"] in self.m.open and self.session(a).quiet:
                asyncio.ensure_future(self.session(a).stop())
        if not self.m.owner(self.chat):
            return
        s = self.m.get(self.chat)
        s.record(t="run", id=self.id, kind=self.kind, title=b["title"], text=line)
        self.m.tell(self.chat, "done", f"{KINDS[self.kind]}: {line}")
        if b["asked_by"] == "agent":                 # it waits for the result
            extra = " Nothing was put in the user's folder. They do that themselves in the run's tab." if self.kind == "swarm" else ""
            asyncio.ensure_future(s.send(f"<run-result kind=\"{self.kind}\" title=\"{b['title']}\">\n{report}\n</run-result>\n\nThe run you suggested has finished.{extra} "
                                         "Tell the user in a few sentences what it means for the task, and what you suggest next.", auto=True, by=f"the {KINDS[self.kind].lower()}"))

    # ---- the monitor ----
    def tokens(self, a):
        s = self.m.open.get(a["sid"])
        now = s.stored + s.out_live + sum(s.agent_calls.values()) if s and s.turn else 0
        return spent(self.m.db.totals(a["sid"])) + now

    def total(self):
        return sum(self.live.get(a["name"], a)["tokens"] for a in self.b["agents"].values())

    async def watch(self):
        """Counts tokens, keeps the budget, and looks for an agent that is stuck. Only a doubt costs a question to a small model."""
        while True:
            await asyncio.sleep(2 * TICK)
            b, live = self.b, {}
            for a in list(b["agents"].values()):
                if a["status"] in ("working", "limit"):
                    try:
                        live[a["name"]] = {"tokens": self.tokens(a), "now": self.read(a), "still": self.still(a)}
                        await self.doubt(a)
                    except Exception as e:           # the run does not depend on being watched
                        print(f"monitor: {e!r}", flush=True)
            if live != self.live:
                self.live = live
                self.tell(ch="run_live", id=self.id, live=live)
            if (n := self.total()) > b["options"]["budget"]:
                await self.pause(why=f"The budget of {b['options']['budget']:,} tokens is used up ({n:,}). Resume to allow half as much again.", cause="budget")
                self.m.tell(self.chat, "ask", f"{KINDS[self.kind]} paused: its budget is used up.")
                return

    def read(self, a):
        """What an agent did since the last look. Returns what it is doing."""
        if a["name"] not in self.seen:
            n = self.m.db.one("select coalesce(max(seq),0) n from events where sid=?", a["sid"])["n"]
            self.seen[a["name"]] = {"seq": n, "calls": [], "looked": time.time(), "new": 0, "now": ""}
        w = self.seen[a["name"]]
        for e in self.m.db.events_after(a["sid"], w["seq"]):
            w["seq"] = e["seq"]
            if e["t"] == "tool":
                i = e["input"]
                arg = next((v for v in i.values() if isinstance(v, str)), "").split("\n")[0]
                w["calls"] = [*w["calls"], f"{e['name']} {json.dumps(i, sort_keys=True)}"][-LATELY:]
                w["now"], w["new"] = f"{e['name']} {arg}"[:160], w["new"] + 1
            elif e["t"] == "text":
                w["now"] = "writing"
        return w["now"]

    def still(self, a):
        """When an agent gave its last sign, if that is long ago and it waits for nothing. 0 otherwise."""
        s, w = self.session(a), self.seen[a["name"]]
        last, put = w.get("mute") or (s.last, s.last)            # `doubt` moves s.last on, which is no sign of life
        last = last if s.last == put else s.last
        return last if a["status"] == "working" and s.status != "waiting" and time.time() - last > STILL else 0

    async def doubt(self, a):
        w, s, o = self.seen[a["name"]], self.session(a), self.b["options"]
        if s.status == "waiting" or a["status"] == "limit":
            return                                   # it waits for the user, or for a limit
        call, n = (Counter(w["calls"]).most_common(1) or [("", 0)])[0]
        why = f"It made the same call {n} times: {call[:200]}" if n >= SAME else f"No sign of it for {SILENT // 60} minutes." if time.time() - s.last > SILENT else ""
        asked = o["watch"] and w["new"] >= 3 and time.time() - w["looked"] > LOOK
        if not why and not asked:
            return
        steps = w["calls"]
        w.update(calls=[], looked=time.time(), new=0)
        if why:
            was, s.last = self.still(a) or s.last, time.time()
            w["mute"] = was, s.last
            self.log(why, a["name"], "warn")
        if not o["monitor"]:
            return self.save()
        v = await self.judge(a, why or "A regular look.", steps)
        if v["state"] == "fine":
            return self.save() if why else None
        if v["state"] == "nudge" and a["nudges"] < 2 and v["say"]:
            a["nudges"] += 1
            self.log(f"Nudged: {v['say']}", a["name"], "warn")
            self.pass_("Monitor", a["name"], "note", v["say"])
            self.save()
            return await s.send(v["say"], auto=True, by="the monitor", now=True)
        self.log(f"Stopped by the monitor. {v['why']}", a["name"], "bad")
        await self.stop(a["name"], f"The monitor stopped it: {v['why']}")

    async def judge(self, a, why, steps):
        out, account = "", self.b["account"]
        async for x in ask.ask(self.m.claude, self.m.db.get("ask_model", account), self.m.account_dir(account), "monitor",
                               {"text": briefs.digest(a, why, steps, self.b["options"]["watch"]), "question": "Is it fine?"}):
            if isinstance(x, dict):
                self.m.db.add_turn(a["sid"], account, "ask", x)
            else:
                out += x
        try:
            return briefs.read_monitor(out)
        except ValueError:
            return {"state": "fine", "why": "", "say": ""}

    async def stop(self, name, why="You stopped it."):
        """Takes one agent out. The others go on."""
        a = self.b["agents"][name]
        if a["status"] not in ("working", "limit"):
            raise ValueError("That agent is not working.")
        a.update(status="stopped", end=time.time(), tokens=self.tokens(a), error=why)
        self.save()
        await self.session(a).interrupt()


# ---- red team -------------------------------------------------------------------
async def red(r):
    b, o = r.b, r.b["options"]
    boss = r.agent("Overseer", "overseer", "read", b["folder"], 0, job="Sets the goals and writes the report")
    if "plan" not in b:
        b["plan"] = await r.ask("plan", boss, briefs.red_plan(b), briefs.read_red_plan, by="you")
        b["title"] = b["plan"]["title"]
        names = [b["plan"]["sides"][0]["name"][:40], b["plan"]["sides"][1]["name"][:40]]
        b["plan"]["sides"][1]["name"] = names[1] if names[1] != names[0] else names[1] + " 2"
        r.gate("The red team is ready. Look at its goals and start it.")
        return
    if not b.get("approved"):
        return r.gate("The red team is ready. Look at its goals and start it.")

    repo = bool(await copies.top(b["folder"]))
    if repo and "git" not in b:
        b["git"] = await copies.start(RUNS / r.id, b["folder"])

    async def place(name):                           # where an agent may try things without touching the user's files
        return await copies.add(b["git"], name) if repo else b["folder"]

    sides = []
    for n, s in enumerate(b["plan"]["sides"]):
        a = r.agent(s["name"], "side", "work" if repo else "look", await place(f"side-{n + 1}"), 1, b["cast"].get("AB"[n]), s["goal"])
        sides.append(a)
    room = "You are in a private copy of the folder, so you may run things and write a test to prove a point. Nothing you change is kept." if repo else \
        "You can read the files and the web. Do not change any file."
    b.setdefault("claims", [])

    async def speak(n, rnd):
        a, other, k = sides[n], sides[1 - n], "AB"[n]
        if rnd == 1:
            if not any(x["to"] == a["name"] for x in b["sent"]):
                r.pass_("Overseer", a["name"], "plan", b["plan"]["sides"][n]["goal"])
            return await r.ask(f"{k}1", a, briefs.side(b, n, room), briefs.read_first)
        theirs = [c for c in b["claims"] if c["side"] != k and c["round"] == rnd - 1]
        mine = "\n".join(f"[{c['id']}] {x['stance']}: {x['why']}" + (f" Evidence: {x['evidence']}" if x["evidence"] else "")
                         for c in b["claims"] if c["side"] == k for x in c["replies"] if x["round"] == rnd - 1)
        return await r.ask(f"{k}{rnd}", a, briefs.reply(b, other["name"], theirs, mine, rnd == o["rounds"]), briefs.read_side, by=other["name"])

    for rnd in range(1, o["rounds"] + 1):
        b["round"] = rnd
        said = await r.every([speak(0, rnd), speak(1, rnd)], 1, "Neither side answered") if f"round {rnd}" not in b["done"] else []

        async def take(said=said, rnd=rnd):
            """Both are entered at once, so neither sees more than the other."""
            news = 0
            for n, d in enumerate(said):
                k, had = "AB"[n], sum(c["side"] == "AB"[n] for c in b["claims"])
                for i, c in enumerate((d or {}).get("claims", []), had + 1):
                    b["claims"].append({"id": f"{k}{i}", "side": k, "round": rnd, "claim": c["claim"], "evidence": c["evidence"], "weight": c["weight"], "replies": [], "ruling": ""})
                    news += 1
            for n, d in enumerate(said):
                for x in (d or {}).get("replies", []):
                    c = next((c for c in b["claims"] if c["id"].lower() == x["to"].lower() and c["side"] != "AB"[n] and c["round"] < rnd), None)
                    if c:
                        c["replies"].append({"round": rnd, **{f: x[f] for f in ("stance", "why", "evidence")}})
                        news += x["stance"] == "dispute"
                if d:
                    r.pass_(sides[n]["name"], sides[1 - n]["name"] if rnd < o["rounds"] else "Jury", "note" if rnd > 1 else "build", d["summary"])
            return 0 if None in said else news
        if not await r.once(f"round {rnd}", take):
            break                                    # all is agreed, or one side is gone

    cast = b["cast"].get("Jury") or [None]
    if o["jury"] == "overseer":
        jurors = [boss]
    else:
        seat = await place("jury")
        jurors = [r.agent(f"Juror {n + 1}", "jury", "read", seat, 2, c, "Rules on each claim") for n, c in enumerate(cast)]
    b["verdicts"] = [v for v in await r.every([r.ask(f"jury {n}", j, briefs.jury(b, n % 2), briefs.read_jury) for n, j in enumerate(jurors)], 1, "The jury did not answer") if v]
    for c in b["claims"]:
        got = [x for v in b["verdicts"] for x in v["rulings"] if x["id"].lower() == c["id"].lower()]
        c["votes"], c["whys"] = [x["ruling"] for x in got], [x["why"] for x in got]
        c["ruling"] = next((k for k, n in Counter(c["votes"]).items() if n * 2 > len(b["verdicts"])), "open")

    async def told():
        for j in jurors:
            if j is not boss:
                r.pass_(j["name"], "Overseer", "review", "\n".join(f"{c['id']}: {c['ruling']}" for c in b["claims"]))
        return True
    await r.once("told", told)
    report = await r.ask("report", boss, briefs.red_report(b))
    n = Counter(c["ruling"] for c in b["claims"])
    r.finish(report, f"{n['proven']} of {len(b['claims'])} claims proven, {n['refuted']} refuted, {n['open']} open.")


# ---- swarm ----------------------------------------------------------------------
async def swarm(r):
    b, o = r.b, r.b["options"]
    if "plan" not in b and not await copies.top(b["folder"]):
        await asyncio.to_thread(copies.weigh, b["folder"])       # before anything is spent
    boss = r.agent("Overseer", "overseer", "read", b["folder"], 0, job="Writes the brief and chooses the version")
    if "plan" not in b:
        b["plan"] = await r.ask("plan", boss, briefs.swarm_plan(b), briefs.read_swarm_plan(o["builders"]), by="you")
        b["title"], had = b["plan"]["title"], {"Overseer", "Monitor"}
        for x in b["plan"]["builders"]:              # a name stands for an agent, a folder and a version
            base = n = re.sub(r"[^\w -]", "", x["name"]).strip()[:30] or "Builder"
            i = 2
            while n in had:
                n, i = f"{base} {i}", i + 1
            had.add(n)
            x["name"] = n
    if not b.get("approved"):
        return r.gate("The swarm is ready. Look at the brief and the checks, and start it.")
    p = b["plan"]
    if "git" not in b:
        b["git"] = await copies.start(RUNS / r.id, b["folder"])
        r.save()
    g, vs = b["git"], b.setdefault("versions", {})

    async def before():
        """How the checks go without any changes, to tell what a version broke from what was broken."""
        here = await copies.add(g, "before")
        if p["setup"]:
            await copies.check(p["setup"], here)
        out = [await copies.check(c["command"], here) for c in p["checks"]]
        for c, x in zip(p["checks"], out):
            if not x["ok"]:
                r.log(f"The check \u201c{c['name']}\u201d fails before any change, so it says little by itself. It ends with: {x['out'].strip()[-200:]}", level="warn")
        return [x["ok"] for x in out]
    base = asyncio.ensure_future(r.once("before", before)) if p["checks"] else None

    async def examine(n, v, here, turn):
        """Collects a version and runs the checks on it."""
        v.update(await copies.harvest(g, v["copy"]))
        v["checks"] = []
        if not v["files"]:
            v.update(state="empty", shown="It changed nothing.")
            return True
        was = await base if base else []
        for c, ok in zip(p["checks"], was):
            v["state"] = f"checking: {c['name']}"
            r.save()
            v["checks"].append({"name": c["name"], "before": ok, **await copies.check(c["command"], here)})
        text = await copies.diff(g, v["commit"], 60_000)
        v["shown"] = f"What changed ({len(v['files'])} files):\n" + "\n".join(f"{f['path']} +{f['add']} -{f['del']}" for f in v["files"][:80]) + f"\n\n```diff\n{text}\n```"
        v["state"] = "built"
        return True

    async def build(n, x):
        name = x["name"]
        v = vs.setdefault(name, {"copy": f"b{n + 1}", "state": "building", "files": [], "checks": [], "commit": "", "review": None, "wins": None, "whys": [], "report": ""})
        here = await copies.add(g, v["copy"])

        async def setup():
            v["state"] = "setting up"
            r.save()
            return await copies.check(p["setup"], here, 1200)
        if p["setup"] and not (await r.once(f"setup {name}", setup))["ok"]:
            r.log("The setup command failed in this copy. The builder was told to look at it.", name, "warn")
        a = r.agent(name, "builder", "work", here, 1, job=x["approach"])
        if not any(y["to"] == name for y in b["sent"]):
            r.pass_("Overseer", name, "plan", x["approach"])
        v["state"] = "building"
        broken = p["setup"] and not b["done"][f"setup {name}"]["ok"] and f"\n\nThe setup command `{p['setup']}` failed here:\n```\n{b['done'][f'setup {name}']['out'][-2000:]}\n```"
        try:
            v["report"] = await r.ask(f"build {name}", a, briefs.builder(b, n) + (broken or ""))
            await r.once(f"examine {name} 0", lambda: examine(n, v, here, 0))
            for turn in range(1, o["fixes"] + 2):
                if v["state"] == "empty":
                    if f"idle {name}" in b["done"]:
                        break
                    r.log("It reported work, but nothing in its copy had changed. It was sent back.", name, "warn")
                    v["report"] = await r.ask(f"idle {name}", a, briefs.IDLE, by="Parachute")
                    await r.once(f"examine {name} idle", lambda: examine(n, v, here, 0))
                    if v["state"] == "empty":
                        break
                bad = [c for c in v["checks"] if not c["ok"] and c["before"] is not False]
                last = turn > o["fixes"]
                if o["checker"]:
                    c = r.agent(f"Checker of {name}", "checker", "read", here, 2, b["cast"].get("Checker"), f"Reviews the version of {name}")
                    if f"review {name} {turn}" not in b["done"]:
                        v["state"] = "in review"
                        r.pass_(name, c["name"], "final", v["report"])
                    try:
                        v["review"] = await r.ask(f"review {name} {turn}", c, briefs.checker(b, v), briefs.read_checker, by=name)
                    except Lost as e:
                        r.log(f"Its review is missing: {e}", name, "warn")
                        v["review"] = None
                good = not bad and (v["review"] or {}).get("verdict") != "fix"
                v["state"] = "built"
                if good or last:
                    break
                if f"fix {name} {turn}" not in b["done"]:
                    v["state"] = "fixing"
                    r.pass_(f"Checker of {name}" if o["checker"] else "Overseer", name, "review", (v["review"] or {}).get("note") or "Checks failed")
                v["report"] += "\n\nAfter the check: " + await r.ask(f"fix {name} {turn}", a, briefs.fix(v), by="the checker")
                await r.once(f"examine {name} {turn}", lambda turn=turn: examine(n, v, here, turn))
        except Lost as e:
            v.update(state="lost", report=v["report"] or str(e))
            r.save()
            raise
        broke = [c["name"] for c in v["checks"] if not c["ok"] and c["before"]]
        if v["state"] != "empty":
            v["state"] = "broken" if broke else "ready"
        r.pass_(name, "Overseer", "fail" if v["state"] != "ready" else "final", f"Broke: {', '.join(broke)}" if broke else v["report"])
        r.save()
        return name

    try:
        await r.every([build(n, x) for n, x in enumerate(p["builders"])], 1, "No version was finished")
    finally:
        if base and not base.done():
            base.cancel()
    made = [n for n in vs if vs[n]["state"] == "ready"] or [n for n in vs if vs[n]["state"] == "broken"]       # better a flawed one than none
    if not made:
        raise Halt("No version changed anything. Write to a builder in its chat, or start again with a clearer task.")

    if len(made) > 1:
        cast = b["cast"].get("Judges") or [None, None]
        by = {n: 0 for n in made}

        async def sit(i, c):
            order = made if i % 2 == 0 else made[::-1]           # each sees them in another order, under letters
            shown = [("PQRSTU"[k], vs[n]) for k, n in enumerate(order)]
            desk = Path(g["home"]) / f"judge-{i + 1}"
            desk.mkdir(exist_ok=True)
            for k, v in shown:
                (desk / f"{k}.diff").write_text(await copies.diff(g, v["commit"], 4_000_000), "utf-8")
            a = r.agent(f"Judge {i + 1}", "jury", "read", str(desk), 3, c, "Compares the versions without knowing who built them")
            d = await r.ask(f"judge {i}", a, briefs.judge(b, shown), briefs.read_judge([k for k, _ in shown]))
            return {"who": a["name"], "names": {k: n for (k, _), n in zip(shown, order)}, **d}
        b["votes"] = [x for x in await r.every([sit(i, c) for i, c in enumerate(cast)], 1, "The judges did not answer") if x]
        for n in made:
            vs[n]["whys"] = []
        for v in b["votes"]:
            for x in v["pairs"]:
                two = [v["names"][k] for k in x["pair"]]
                win = v["names"].get(x["better"])
                for n in two:
                    by[n] += 1 if n == win else 0 if win else .5
                    vs[n]["whys"].append(f"{'Better than' if n == win else 'Worse than' if win else 'Level with'} {two[1 - two.index(n)]}: {x['why']}")
        for n in made:
            vs[n]["wins"] = by[n]

        async def told():
            for v in b["votes"]:
                r.pass_(v["who"], "Overseer", "review", "\n".join(f"{' against '.join(v['names'][k] for k in x['pair'])}: {v['names'].get(x['better'], 'level')}" for x in v["pairs"]))
            return True
        await r.once("told", told)
        top = [n for n in made if by[n] == max(by.values())]
        b["winner"] = top[0] if len(top) == 1 else (await r.ask("choose", boss, briefs.choose(b, top), briefs.read_choose(top)))["winner"]
    else:
        b["winner"] = made[0]
    r.save()
    report = await r.ask("report", boss, briefs.swarm_report(b))
    f = vs[b["winner"]]["files"]
    r.finish(report, f"{b['winner']} won out of {len(p['builders'])}: {len(f)} file{'s' if len(f) != 1 else ''} changed. It waits for you to use it.")


# ---- all runs -------------------------------------------------------------------
class Runs:
    def __init__(self, mgr):
        self.m, self.open, self.waits = mgr, {}, {}              # waits: run -> its chat, while its plan waits for the user
        for row in mgr.db.all("select * from runs"):
            b = json.loads(row["body"])
            if b["state"] == "working":              # the server stopped under it
                b.update(state="paused", why="Parachute was restarted.", cause="restart")
                for a in b["agents"].values():
                    if a["status"] in ("working", "limit"):
                        a["status"] = "waiting"
                mgr.db.run("update runs set body=? where id=?", json.dumps(b, ensure_ascii=False), row["id"])
            elif b["state"] == "review":
                self.waits[row["id"]] = row["chat"]

    def wait(self, r):
        """Notes whether the plan of a run waits for the user. True when that is news."""
        now = r.b["state"] == "review"
        if now == (r.id in self.waits):
            return False
        self.waits[r.id] = r.chat
        if not now:
            del self.waits[r.id]
        return True

    def get(self, rid):
        if rid not in self.open:
            row = self.m.db.one("select * from runs where id=?", rid)
            if not row:
                raise KeyError(rid)
            self.open[rid] = Run(self.m, row)
        return self.open[rid]

    def of(self, chat):
        """The runs of a chat, newest first, without what is in them."""
        out = []
        for row in self.m.db.all("select id from runs where chat=? order by created desc limit 50", chat):
            v = self.get(row["id"]).b
            out.append({"id": row["id"], "kind": self.get(row["id"]).kind, **{k: v[k] for k in ("title", "state", "created")}, "winner": v.get("winner", "")})
        return out

    def folders(self, cwd):
        """Where the work can be: a project's linked folders first, as its own folder seldom holds the code."""
        out = [str(cwd)]
        if projects.is_project(cwd) and Path(cwd).parent == projects.HOME:
            v = projects.view(cwd)
            out = [*(f["path"] for f in v["folders"] if f["access"] == "edit" and Path(f["path"]).is_dir()), *out]
        return out

    async def form(self, chat):
        """What the page needs to offer a run."""
        row = self.m.db.one("select cwd from sessions where id=?", chat)
        all_ = self.folders(row["cwd"])
        repo = [bool(await copies.top(f)) if Path(f).is_dir() else False for f in all_]
        return {"folders": [{"path": f, "repo": r} for f, r in zip(all_, repo)], "defaults": DEFAULTS, "bounds": BOUNDS, "runs": self.of(chat)}

    def options(self, kind, o):
        out = dict(DEFAULTS[kind])
        for k, v in (o or {}).items():
            if k not in out or not isinstance(v, type(out[k])):
                raise ValueError(f"Not an option: {k}")
            out[k] = min(BOUNDS[k][1], max(BOUNDS[k][0], v)) if k in BOUNDS else v[:1000] if isinstance(v, str) else v
        if out["mode"] not in ("", "acceptEdits", "auto") or out.get("jury", "fresh") not in ("fresh", "overseer"):
            raise ValueError("Not an option.")
        return out

    def cast(self, kind, row):
        """Who does what, where that is not the chat's own model: a jury from several providers is harder to fool than three of one."""
        ready = [row["provider"], *(p for p in NAMES if p != row["provider"] and (p == "claude" or self.m.providers.known.get(p, {}).get("ready")))]

        def who(p):
            model, effort = (row["model"], row["effort"]) if p == row["provider"] else self.m.providers.default(p, row["account"])
            return {"provider": p, "model": model, "effort": effort}
        own = who(row["provider"])
        if kind == "redteam":
            return {"A": own, "B": own, "Jury": [who(p) for p in ready[:3]]}
        return {"Checker": own, "Judges": [own, who(ready[1]) if len(ready) > 1 else own]}

    def casting(self, v):
        """A choice from the page: a provider and a model it has."""
        p, model = str(v.get("provider")), str(v.get("model") or "")
        if p not in NAMES or p != "claude" and not self.m.providers.known.get(p, {}).get("ready"):
            raise ValueError("That provider is not signed in: Settings, Accounts.")
        if not re.fullmatch(r"[\w.:\[\]/ ()-]{0,80}", model):
            raise ValueError("Not a model.")
        return {"provider": p, "model": model, "effort": str(v.get("effort") or "")[:20]}

    def new(self, chat, kind, task, options=None, folder="", by="user"):
        m = self.m
        row = m.db.one("select * from sessions where id=?", chat)
        if not row:
            raise KeyError(chat)
        if kind not in KINDS:
            raise ValueError("A run is a redteam or a swarm.")
        if row["run"]:
            raise ValueError("This chat is part of a run already.")
        if row["provider"] == "local":
            raise ValueError("Local models support text chat only.")
        if projects.is_plain(row["cwd"]):
            raise ValueError("A chat without a folder has nothing for the agents to read or change. Start one in a folder.")
        if projects.restricted(row["cwd"]):
            raise ValueError("This project limits which folders may be used, and the agents of a run are not held to that yet. Lift the limit on the project page, or use a chat outside it.")
        task = str(task or "").strip()[:20_000]
        if not task:
            raise ValueError("Say what it is about.")
        if any(self.get(x["id"]).b["state"] == "working" for x in self.of(chat)):
            raise ValueError("A run of this chat is still working. Wait for it, or stop it.")
        folder = os.path.normpath(str(Path(row["cwd"]) / folder)) if folder else self.folders(row["cwd"])[0]
        if not Path(folder).is_dir():
            raise ValueError(f"Folder not found: {folder}")
        rules = ""
        if projects.is_project(row["cwd"]) and Path(row["cwd"]).parent == projects.HOME:
            rules = projects.view(row["cwd"])["instructions"].strip()[:8000] if os.path.normcase(folder) != os.path.normcase(row["cwd"]) else ""
        said = "" if by == "agent" else "\n\n".join(recall.lines(m.db.events(chat, limit=600)))[-16_000:]
        rid, now = uuid.uuid4().hex[:12], time.time()
        body = {"title": " ".join(task.split())[:60], "task": task, "state": "working", "why": "", "created": now, "updated": now, "folder": folder, "rules": rules, "context": said,
                "account": row["account"], "asked_by": by, "base": {k: row[k] for k in ("provider", "model", "effort", "login", "mode")},
                "options": self.options(kind, options), "cast": self.cast(kind, row), "agents": {}, "sent": [], "log": [], "done": {}, "asked": {}}
        m.db.run("insert into runs(id,chat,kind,created,body) values(?,?,?,?,?)", rid, chat, kind, now, json.dumps(body, ensure_ascii=False))
        r = self.get(rid)
        if row["title"] == "New session":
            m.db.update(chat, title=f"{KINDS[kind]}: {body['title']}"[:60])
            m.push_session(chat)
        m.get(chat).record(t="run", id=rid, kind=kind, title=body["title"], text="",
                           **({"prompt": task} if kind == "redteam" and by == "user" else {}))
        r.go()
        return r

    async def act(self, rid, b):
        """One press on the page."""
        r, do = self.get(rid), b.get("do")
        s = r.b["state"]
        if do == "start":
            if s != "review":
                raise ValueError("It is not waiting for a start.")
            self.edit(r, b)
            r.b["approved"] = True
            r.log("Started.")
            r.go()
        elif do == "edit":                           # changed, and not started yet
            if s != "review":
                raise ValueError("A plan can be changed until it starts.")
            self.edit(r, b)
            r.save()
        elif do == "pause":
            if s != "working":
                raise ValueError("It is not working.")
            await r.pause()
        elif do == "resume":
            if s not in ("paused", "stopped"):
                raise ValueError("It is not paused.")
            if r.total() > r.b["options"]["budget"]:
                r.b["options"]["budget"] = int(max(r.b["options"]["budget"], r.total()) * 1.5)
            r.seen = {}
            out = [a for a in r.b["agents"].values() if a["status"] == "stopped"]
            makers = [a for a in r.b["agents"].values() if a["role"] == "builder"]
            for a in out:                            # who the run cannot do without comes back. A builder stays out while there are others
                if a["role"] != "builder" or all(x["status"] in ("stopped", "failed") for x in makers):
                    a.update(status="waiting", error="")
            r.go()
        elif do == "stop":
            if s in OVER:
                raise ValueError("It has ended.")
            await r.pause("stopped", "Stopped by you.")
        elif do == "drop":
            await r.stop(b["who"])
        elif do == "say":
            await self.say(r, b["who"], str(b.get("text") or ""))
        elif do in ("apply", "branch"):
            await self.use(r, do, b["who"])
        else:
            raise ValueError("Unknown request")
        return r.view()

    def edit(self, r, b):
        """What the user changed in the plan before the start."""
        p, new = r.b["plan"], b.get("plan") or {}
        for k in ("question", "evidence", "brief", "setup"):
            if k in p and isinstance(new.get(k), str):
                p[k] = new[k].strip()[:20_000]
        for k, f in (("sides", "goal"), ("builders", "approach")):
            for x, y in zip(p.get(k, []), new.get(k) or []):
                x[f] = str(y.get(f) or "").strip()[:6000] or x[f]
        if "checks" in p and isinstance(new.get("checks"), list):
            p["checks"] = [{"name": str(x.get("name") or x["command"])[:80], "command": str(x["command"]).strip()[:2000]} for x in new["checks"] if str(x.get("command") or "").strip()][:8]
        if "options" in b:
            r.b["options"] = self.options(r.kind, {**r.b["options"], **b["options"], **({"builders": len(p["builders"])} if r.kind == "swarm" else {})})
        for k, v in (b.get("cast") or {}).items():
            if k in ("A", "B", "Checker", "Jury", "Judges") or k in [x["name"] for x in p.get("builders", [])]:
                r.b["cast"][k] = [self.casting(x) for x in v][:3] if isinstance(v, list) else self.casting(v)
        if not (r.b["cast"].get("Jury") or r.b["cast"].get("Judges")):
            raise ValueError("Someone has to judge.")

    async def say(self, r, who, text):
        """A message from the user to one agent. While it works, it joins its turn."""
        if not text.strip():
            raise ValueError("Write a message first.")
        a = r.b["agents"][who]
        r.pass_("You", who, "note", text)
        r.save()
        await r.session(a).send(text, now=a["status"] == "working")

    async def use(self, r, do, who):
        v = (r.b.get("versions") or {}).get(who)
        if not v or not v["commit"]:
            raise ValueError("There is no such version.")
        if r.b["state"] == "working":
            raise ValueError("Wait until the run has ended, or pause it.")
        if do == "apply":
            if r.b.get("used"):
                raise ValueError(f"{r.b['used']} is in your folder already. Undo that first if you want another version.")
            await copies.apply(r.b["git"], v["copy"])
            r.b["used"] = who
            r.log(f"Put the version of {who} in {r.b['git']['root']}.")
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", f"{r.b['title']} {who}".lower()).strip("-")[:60]
            v["branch"] = await copies.branch(r.b["git"], f"swarm/{slug}-{r.id[:4]}", v["commit"])
            r.log(f"Kept the version of {who} as the branch {v['branch']}.")
        r.save()

    async def diff(self, rid, who):
        r = self.get(rid)
        v = (r.b.get("versions") or {}).get(who)
        if not v or not v["commit"]:
            return ""
        return await copies.diff(r.b["git"], v["commit"])

    async def drop(self, rid):
        """Deletes a run with its chats and copies. Branches and what was put in the folder stay."""
        r = self.get(rid)
        await r.pause("stopped", "")
        for a in r.b["agents"].values():
            await self.m.erase(a["sid"])
        await copies.drop(RUNS / r.id, r.b.get("git"))
        self.m.db.run("delete from runs where id=?", rid)
        self.open.pop(rid, None)
        if r.due:
            r.due.cancel()                           # or the page would hear of it again after it is gone
        r.tell(ch="run_gone", id=rid)

    async def forget(self, chat):
        for row in self.m.db.all("select id from runs where chat=?", chat):
            await self.drop(row["id"])

    async def close(self):
        for r in self.open.values():
            for t in (r.task, r.eye):
                if t and not t.done():
                    t.cancel()

    # ---- for the chats of a run, called from sessions.py ----
    def who(self, row):
        try:
            return next((a for a in self.get(row["run"]).b["agents"].values() if a["sid"] == row["id"]), None)
        except KeyError:
            return None                              # its run was deleted under it

    def argv(self, row):
        """Claude's launch flags for an agent, in place of those for lean tools."""
        a = self.who(row)
        return ["--tools", TOOLS[a["tools"] if a else "read"], "--strict-mcp-config"]

    def reads(self, row):
        """Whether it is an agent that only looks. Its bridge then holds it to that, without asking the user."""
        return bool(row["run"]) and (self.who(row) or {}).get("tools") != "work"

    def fence(self, row, hook):
        """Keeps the file tools of an agent in its own folder: ("deny", why) or None."""
        a, tool, i = self.who(row), hook.get("tool_name"), hook.get("tool_input") or {}
        if tool in WRITES:
            if not a or a["tools"] != "work":
                return "deny", "You only read here."
            root = projects._real(row["cwd"], self.root(row))
            if not all(projects._within(p, root) for p in projects._targets(tool, i, hook.get("cwd") or row["cwd"])):
                return "deny", "Outside your copy of the folder. Work only in your copy."
        elif tool in ("Bash", "PowerShell"):
            g, cmd = (self.get(row["run"]).b.get("git") or {}) if a else {}, str(i.get("command", "")).replace("\\", "/").lower()
            at = str(g.get("root", "")).replace("\\", "/").lower()
            bash = re.sub(r"^([a-z]):", r"/\1", at)
            if at and any(re.search(re.escape(x) + r"(?![\w.-])", cmd) for x in (at, bash)):
                return "deny", "That names the original folder. Work only in your copy."
        return None

    def root(self, row):
        """The whole copy, as the chat may be in a folder within it."""
        g = self.get(row["run"]).b.get("git") or {}
        if g:
            home = Path(g["home"])
            for p in (Path(row["cwd"]), *Path(row["cwd"]).parents):
                if p.parent == home:
                    return str(p)
        return row["cwd"]


async def suggest(s, a):
    """The tool: Claude proposes a run, the user decides."""
    m, row = s.m, s.row
    kind, task, why = a.get("kind"), str(a.get("task") or "").strip(), str(a.get("why") or "").strip()
    if kind not in KINDS or not task:
        raise ValueError("Give a kind, redteam or swarm, and a task.")
    if row["run"] or s.auto:
        raise ValueError("Only the user can start a run here.")
    if not m.db.get("offer_runs", row["account"]):
        raise ValueError("The user turned off suggestions of runs. They can still type /redteam or /swarm.")
    if s.offered:
        raise ValueError("You already suggested a run since the user last wrote. Go on without one.")
    s.offered = True
    if no := await s.consent(FULL, {"kind": kind, "task": task[:20_000], "why": why[:600], **({"folder": str(a["folder"])} if a.get("folder") else {})}, []):
        return "The user does not want that now. Go on with the task yourself, and do not suggest it again for this task." + (f" They said: {no}" if no != DECLINED else "")
    r = m.runs.new(s.id, kind, task, folder=str(a.get("folder") or ""), by="agent")
    m.hub.send(ch="ui", sid=s.id, open="run", id=r.id, title=KINDS[kind], where="side")
    return f"The user agreed. The {KINDS[kind].lower()} is being set up. Its panel is in this chat, right here: the user reads the plan there, starts it, and follows it. Its result arrives here as a message. End your turn now with one sentence that says so."


DECLINED = "The user declined this. Ask what they want instead."
