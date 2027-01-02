"""Who can answer in a chat: local models and subscriptions through each maker's own program and sign-in.

Claude's accounts are Parachute's accounts, with their own chats and settings (`accounts`). The sign-ins of the other two are a
plain list (`logins`) that every account may use. A chat has a provider and, unless that is Claude, a login.
A "lane" is one of these as a chat sees it: "claude", "chatgpt:main". `sessions.lanes` keeps what the chat left there.
"""
import asyncio
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from . import acp, codex, projects, window
from .local_chat import LocalChat
from .limits import current, over
from .config import ACCOUNTS, NAMES, NO_WINDOW, SKILL_PLUGIN, child_env

INSTALL = {"chatgpt": "irm https://chatgpt.com/codex/install.ps1 | iex", "gemini": "irm https://antigravity.google/cli/install.ps1 | iex"}
# Google keeps its sign-in in the Windows keyring, one for each Windows user, and its terms bar pooling accounts.
SINGLE = {"gemini"}


def lane(row):
    return "claude" if (row["provider"] or "claude") == "claude" else f"{row['provider']}:{row['login']}"


def of(model):
    """The provider of a model named without one."""
    m = str(model or "").lower()
    if m.startswith("local:"):
        return "local"
    return "chatgpt" if re.match(r"gpt|codex|o\d", m) else "gemini" if m.startswith("gemini") else "claude"


def find(p):
    """The provider's program, also where its desktop app keeps a copy."""
    local, home = Path(os.environ.get("LOCALAPPDATA", "")), Path.home()
    if p == "chatgpt":
        near = [home / ".codex/plugins/.plugin-appserver/codex.exe", *(local / "OpenAI/Codex/bin").glob("*/codex.exe"), *(local / "Programs/OpenAI/Codex/bin").glob("codex.exe")]
        near = sorted((f for f in near if f.is_file()), key=lambda f: -f.stat().st_mtime)
        return next((w for w in [shutil.which("codex")] if w and w.lower().endswith(".exe")), None) or (str(near[0]) if near else None)
    near = local / "agy/bin/agy.exe"
    return shutil.which("agy") or (str(near) if near.is_file() else None)


class Providers:
    def __init__(self, mgr):
        self.m, self.seen, self.asking = mgr, {}, {}
        self.known = mgr.db.get("providers") or {}             # models and names as last seen, so menus are there at once

    # ---- sign-ins ----
    def logins(self, p):
        return (self.m.db.get("logins") or {}).get(p) or []

    def login(self, p, lid):
        x = next((x for x in self.logins(p) if x["id"] == lid), None)
        if not x:
            raise ValueError(f"That {NAMES.get(p, p)} account is no longer here.")
        return x

    def env(self, p, lid):
        d = self.login(p, lid)["dir"]
        return {"CODEX_HOME": d} if p == "chatgpt" and d else {}

    def save(self, p, rows):
        self.m.db.set("logins", {**self.m.db.get("logins"), p: rows})
        self.m.tell_settings()

    def add(self, p, name):
        if p in SINGLE:
            raise ValueError("Google allows one sign-in for each Windows user here.")
        if p not in INSTALL:
            raise ValueError("Unknown provider")
        lid = uuid.uuid4().hex[:8]
        d = ACCOUNTS / f"{p}-{lid}"
        d.mkdir(parents=True)
        self.save(p, [*self.logins(p), {"id": lid, "name": name, "dir": str(d)}])
        return lid

    def rename(self, p, lid, name):
        self.save(p, [{**x, "name": name or x["name"]} if x["id"] == lid else x for x in self.logins(p)])

    def drop(self, p, lid):
        x = self.login(p, lid)
        if lid == "main":
            raise ValueError("This is the sign-in of the program itself, so it stays.")
        self.save(p, [y for y in self.logins(p) if y["id"] != lid])
        self.seen.pop(f"{p}:{lid}", None)
        return Path(x["dir"])

    def commands(self, p):
        """What signing in runs, in a terminal the user sees. Without the program, its maker's installer comes first."""
        exe = find(p)
        if not exe:
            sh = shutil.which("pwsh") or shutil.which("powershell")
            return [sh, "-NoLogo", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", INSTALL[p]], f"Install {NAMES[p]}"
        return [exe, "login"], f"Sign in to {NAMES[p]}"

    # ---- what they offer ----
    def argv(self, p, lean=True):
        exe = find(p)
        if not exe:
            raise ValueError(f"{NAMES[p]} is not set up yet: Settings, Accounts.")
        return [exe, "app-server", *(codex.LEAN if lean else ())] if p == "chatgpt" else [exe, "acp"]

    async def look(self, p, lid, fresh=False):
        """{signed_in, email, plan, limits, models} of a login, asked at most every 5 minutes. Costs no tokens."""
        k, now = f"{p}:{lid}", time.time()
        if (x := self.seen.get(k)) and now - x["at"] < (10 if fresh else 30 if over(x.get("limits") or []) else 300):
            return x
        if not (t := self.asking.get(k)):
            t = self.asking[k] = asyncio.ensure_future(self._look(p, lid))
            t.add_done_callback(lambda _: self.asking.pop(k, None))
        return await asyncio.shield(t)

    async def _look(self, p, lid):
        try:
            if not find(p):
                out = {"signed_in": False, "installed": False}
            else:
                out = {"installed": True, **await asyncio.wait_for((codex if p == "chatgpt" else acp).look(self.argv(p), self.env(p, lid)), 25)}
        except (RuntimeError, OSError, ValueError, asyncio.TimeoutError) as e:
            out = {"signed_in": bool(self.seen.get(f"{p}:{lid}", {}).get("signed_in")), "installed": True, "error": str(e) or "Timed out",
                   "limits": [x for x in self.seen.get(f"{p}:{lid}", {}).get("limits") or [] if (x["resets"] or 0) > time.time()]}
        self.seen[f"{p}:{lid}"] = out = {"at": time.time(), **out}
        if out.get("models"):
            self.learn(p, out["models"])
        x = next((x for x in self.logins(p) if x["id"] == lid), {})
        if p in SINGLE and out.get("email") and x and x["name"] != out["email"] and (x["name"] == "Google" or "@" in x["name"]):
            self.rename(p, lid, out["email"])                  # a name the user gave stays
        if out["signed_in"] and not self.known.get(p, {}).get("ready"):
            self.keep(p, ready=True)
        return out

    def learn(self, p, models):
        if models != self.known.get(p, {}).get("models"):
            self.keep(p, models=models)

    def keep(self, p, **f):
        self.known = {**self.known, p: {**self.known.get(p, {}), **f}}
        self.m.db.set("providers", self.known)
        self.m.hub.send(ch="providers", providers=self.view())

    def view(self):
        """For the page: names, models, and whether anyone was ever signed in."""
        return {p: {"name": n, "models": self.known.get(p, {}).get("models", []), "ready": p == "claude" or bool(self.known.get(p, {}).get("ready")),
                    "single": p in SINGLE, "installed": p == "claude" or bool(find(p)), "install": INSTALL.get(p, "")} for p, n in NAMES.items() if p != "local"}

    async def limits(self, p, lid, fresh=False):
        """As `Limits` gives them. A running chat of that login answers without a process of its own."""
        k = f"{p}:{lid}"
        s = next((s for s in self.m.open.values() if s.ran_on == k and s.proc and s.proc.returncode is None and s.status != "starting" and not s.stopping), None)
        old = self.seen.get(k)
        if s and old and old.get("signed_in"):
            if time.time() - old["at"] < (10 if p == "chatgpt" else 45):       # for Gemini even a running chat starts a process to ask
                return old
            try:
                rows = (await s.control("get_usage", timeout=10))["windows"]
                if not over(rows):
                    self.seen[k] = {**old, "at": time.time(), "limits": rows, "error": ""}
                    return self.seen[k]
            except (RuntimeError, OSError, KeyError, asyncio.TimeoutError):
                pass
        return await self.look(p, lid, fresh)

    def lanes(self):
        return [(p, x["id"]) for p in INSTALL if self.known.get(p, {}).get("ready") for x in self.logins(p)]

    async def all_limits(self, fresh=False, tell=lambda k: None):
        """Reads every login that is ready, and says of each when it is done."""
        async def one(p, i):
            await self.limits(p, i, fresh)
            tell(f"{p}:{i}")
        await asyncio.gather(*(one(p, i) for p, i in self.lanes()))
        return self.known_limits()

    def known_limits(self):
        """For the usage bar: every login that is signed in, as last read."""
        ks = self.lanes()
        got = [self.seen.get(f"{p}:{i}") or {} for p, i in ks]
        return {f"{p}:{i}": {"at": r["at"], "limits": current(r.get("limits") or []), "plan": r.get("plan") or "", **({"error": r["error"]} if r.get("error") else {})}
                for (p, i), r in zip(ks, got) if r.get("signed_in")}

    def default(self, p):
        """(model, effort) a provider starts with, chosen in Settings or else its own default."""
        if p == "claude":
            return self.m.db.get("model"), self.m.db.get("effort")
        mine, all_ = (self.m.db.get("models") or {}).get(p) or {}, self.known.get(p, {}).get("models") or []
        if p == "local":
            return mine.get("model") or "", ""
        m = next((x for x in all_ if x["value"] == mine.get("model")), None) or next((x for x in all_ if x.get("default")), None) or (all_ or [{}])[0]
        model = m.get("value") or mine.get("model") or ""
        return model, mine.get("effort") or ("medium" if "medium" in m.get("supportedEffortLevels", ()) else m.get("effort") or "")

    def called(self, p, model):
        """A model's name as the menus show it."""
        all_ = self.m.catalog["models"] if p == "claude" else self.known.get(p, {}).get("models") or []
        return next((x["displayName"].replace(" (recommended)", "") for x in all_ if x["value"] == model), model or "its default model")

    def usual(self, p):
        """The login new chats use."""
        want, all_ = (self.m.db.get("login") or {}).get(p), self.logins(p)
        return next((x["id"] for x in all_ if x["id"] == want), all_[0]["id"] if all_ else "main")

    # ---- a chat ----
    async def spawn(self, s, row):
        """The bridge that stands in for `claude` in this chat."""
        p, cwd = row["provider"], row["cwd"]
        if p == "local":
            return LocalChat(s, row)
        if projects.restricted(cwd):
            if p != "chatgpt":
                raise ValueError("This project limits which folders may be used. Switch to Claude for project files or ChatGPT for conversation only.")
            cwd = str(projects.PLAIN)  # Keep the project on the chat, never give its paths to the bridge.
        if projects.is_plain(cwd) and p == "gemini":
            raise ValueError("Parachute cannot keep Gemini away from the files of this computer, so it does not run in a chat without a folder. Switch this chat to Claude or ChatGPT.")
        args, plain, env = projects.session_args(cwd, s.rules(row)), projects.is_plain(cwd), self.env(p, row["login"])
        here = s.lanes(row).get(lane(row)) or {}
        roots = [SKILL_PLUGIN / "skills", self.m.config_dir(row["account"]) / "skills", Path(cwd) / ".claude" / "skills"]
        o = {"argv": [*self.argv(p), *codex.plain(env)] if plain else self.argv(p, bool(row["lean"])), "env": env, "plain": plain, "reads": self.m.runs.reads(row), "run": bool(row["run"]), "cwd": cwd, "model": row["model"], "effort": row["effort"], "mode": row["mode"],
             "thread": here.get("thread") or "", "rules": args[args.index("--append-system-prompt") + 1] if "--append-system-prompt" in args else "",
             "folders": [args[i + 1] for i, a in enumerate(args) if a == "--add-dir"], "skills": [str(r) for r in roots if r.is_dir()],
             "tools": window.tools(s), "mcp": self.m.mcp_url(s.id), "recall": lambda: s.recall(0)}
        return await (codex.Codex if p == "chatgpt" else acp.Gemini)(o).spawn()
