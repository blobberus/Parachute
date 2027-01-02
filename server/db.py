"""SQLite store: settings, sessions, recorded events, per-turn usage, paired devices."""
import json
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar

from .config import DB, DEFAULTS, OWN

WHO = ContextVar("who", default="")         # the account of the paired device this request came from, "" on this computer

SCHEMA = """
create table if not exists kv(k text primary key, v text);
create table if not exists sessions(
  id text primary key, title text, cwd text, account text, model text, effort text,
  mode text, lean integer, created real, updated real, archived integer default 0,
  started integer default 0, context integer default 0, window integer default 0,
  resume_path text default '');
create table if not exists events(
  sid text, seq integer, ts real, body text, primary key(sid, seq)) without rowid;
create table if not exists turns(
  sid text, ts real, account text, kind text, model text, input integer, output integer,
  cache_read integer, cache_write integer, cost real);
create index if not exists turns_ts on turns(ts);
create index if not exists turns_sid on turns(sid);
create table if not exists turn_info(
  sid text, ts real, account text, effort text, calls integer, agent_calls integer);
create index if not exists turn_info_ts on turn_info(ts);
create table if not exists rebuilds(sid text, ts real, account text, model text, cause text, tokens integer);
create index if not exists rebuilds_ts on rebuilds(ts);
create table if not exists queue(id integer primary key autoincrement, sid text, body text);
create table if not exists devices(hash text primary key, name text, created real, seen real);
create table if not exists peers(
  id text primary key, name text, url text, token text, account text, added real);
create table if not exists runs(id text primary key, chat text, kind text, created real, body text);
"""


class Store:
    def __init__(self, path=DB):
        self.c = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.c.execute("pragma journal_mode=wal")
        self.c.execute("pragma synchronous=normal")
        self.c.executescript(SCHEMA)
        have = {r["name"] for r in self.all("pragma table_info(sessions)")}
        for col in ("fork_from", "seed"):
            if col not in have:
                self.run(f"alter table sessions add column {col} text default ''")
        if "pinned" not in have:
            self.run("alter table sessions add column pinned integer default 0")
        if "autocontinue" not in have:
            self.run("alter table sessions add column autocontinue integer default 0")
            self.run("alter table sessions add column limit_until real default 0")     # when the plan limit that stopped it ends
        if "cached" not in have:                                         # the prompt cache of the chat itself, see saving.py
            for col in ("called real default 0",                         # its last model call
                        "cached real default 0",                         # when its cache was last read: that call, or a side question
                        "cache_ttl integer default 3600", "cache_model text default ''",
                        "compacted integer default 0",                   # since its last call
                        "summary text default ''", "summary_at real default 0",
                        "summary_for real default 0"):                   # the `called` it was written after
                self.run(f"alter table sessions add column {col}")
            self.run("update sessions set called=updated, cached=updated where started=1 and context>0")    # near enough
        if "provider" not in have:                                       # who answers, see providers.py
            for col in ("provider text default 'claude'", "login text default ''",
                        "lanes text default '{}'",                       # what the chat left with each provider it was with
                        "fallback text default ''"):                     # where to go on when a plan limit stops it, as JSON
                self.run(f"alter table sessions add column {col}")
        if "reach" not in have:                                          # off, ask or auto, see reach.py; '' is off: a chat from before
            self.run("alter table sessions add column reach text default ''")
        if "cleared" not in have:
            self.run("alter table sessions add column claude_id text default ''")     # its transcript's name, '' for the chat's own id
            self.run("alter table sessions add column cleared text default ''")       # what /clear set aside, as JSON, see Manager.clear
            self.run("alter table sessions add column unseen integer default 0")      # it replied while nobody looked
        if "run" not in have:
            self.run("alter table sessions add column run text default ''")           # the red team or swarm it is an agent of, see runs.py
        if "role" not in {r["name"] for r in self.all("pragma table_info(devices)")}:
            self.run("alter table devices add column role text default 'full'")       # full, or view: only looks at chats
            self.run("alter table devices add column account text default ''")        # the one it belongs to, '' for this computer
            self.run("update devices set account='main' where name='Phone'")
        if "push" not in {r["name"] for r in self.all("pragma table_info(devices)")}:
            self.run("alter table devices add column push text default ''")           # where its notifications go
        if self.get("effects").get("weave") is False and not self.one("select 1 x from kv where k='pattern'"):
            self.set("pattern", {**DEFAULTS["pattern"], "kind": "none"})       # it used to be an on-off effect

        for a in self.get("accounts"):
            self.adopt(a["id"])
        self.split()

    def split(self):
        """Once: chats used to follow the account in use. Each now belongs to the account that last answered in it."""
        if self.one("select 1 x from kv where k='chats_split'"):
            return
        ids = [a["id"] for a in self.get("accounts")]
        for r in self.all("select sid, account, max(ts) from turns where kind='chat' group by sid"):
            if r["account"] in ids:
                self.run("update sessions set account=? where id=?", r["account"], r["sid"])
        self.run("insert into kv values('chats_split','true')")

    def all(self, q, *a):
        return [dict(r) for r in self.c.execute(q, a)]

    def one(self, q, *a):
        r = self.c.execute(q, a).fetchone()
        return dict(r) if r else None

    def run(self, q, *a):
        self.c.execute(q, a)

    # settings
    def key(self, k, account=""):
        """Main keeps the plain names, so settings from before accounts had their own still apply to it."""
        account = account or (self.get("account") if k in OWN else "")
        return f"{k}@{account}" if k in OWN and account != "main" else k

    def adopt(self, account):
        """A new account starts with a copy of the settings in use, and changes on its own from there."""
        for k in OWN:
            if account != "main" and not self.one("select 1 x from kv where k=?", f"{k}@{account}"):
                self.run("insert into kv values(?,?)", f"{k}@{account}", json.dumps(self.get(k)))

    def forget(self, account):
        for k in OWN:
            self.run("delete from kv where k=?", f"{k}@{account}")

    def get(self, k, account=""):
        if k == "account" and WHO.get():
            return WHO.get()
        r = self.one("select v from kv where k=?", self.key(k, account))
        return json.loads(r["v"]) if r else DEFAULTS.get(k)

    def set(self, k, v):
        self.run("insert or replace into kv values(?,?)", self.key(k), json.dumps(v))

    def settings(self, account=None):
        """As the device that asks sees them, or one of `account`: only its own account. "" is this computer."""
        t = WHO.set(WHO.get() if account is None else account)
        try:
            out = {k: self.get(k) for k in DEFAULTS}
            if WHO.get():
                out["accounts"] = [a for a in out["accounts"] if a["id"] == WHO.get()]
            return out
        finally:
            WHO.reset(t)

    @contextmanager
    def together(self):
        """All of the changes inside, or none."""
        self.run("begin")
        try:
            yield
        except BaseException:
            self.run("rollback")
            raise
        self.run("commit")

    # sessions
    def update(self, sid, **f):
        cols = ",".join(f"{k}=?" for k in f)
        self.run(f"update sessions set {cols} where id=?", *f.values(), sid)

    def add_event(self, sid, body, seq=0):
        seq = seq or self.one("select coalesce(max(seq),0)+1 n from events where sid=?", sid)["n"]
        self.run("insert into events values(?,?,?,?)", sid, seq, time.time(),
                 json.dumps(body, ensure_ascii=False))
        return seq

    def events(self, sid, before=0, limit=400, kinds=()):
        """The newest `limit` events, oldest first; pass `before` to page back."""
        if kinds:
            q = "select seq,ts,body from events where sid=? and json_extract(body,'$.t') in (%s) order by seq desc limit ?"
            rows = self.all(q % ",".join("?" * len(kinds)), sid, *kinds, limit)
            return [{"seq": r["seq"], "ts": r["ts"], **json.loads(r["body"])} for r in reversed(rows)]
        rows = self.all("select seq,ts,body from events where sid=? and (?=0 or seq<?) "
                        "order by seq desc limit ?", sid, before, before, limit)
        return [{"seq": r["seq"], "ts": r["ts"], **json.loads(r["body"])} for r in reversed(rows)]

    def events_after(self, sid, seq):
        return [{"seq": r["seq"], "ts": r["ts"], **json.loads(r["body"])} for r in
                self.all("select seq,ts,body from events where sid=? and seq>? order by seq limit 400", sid, seq)]

    # usage
    def add_turn(self, sid, account, kind, model_usage, info=None):
        """`info` is (effort, calls of the chat itself, calls of its agents). It has the time of the turn's rows in `turns`."""
        now = time.time()
        if info:
            self.run("insert into turn_info values(?,?,?,?,?,?)", sid, now, account, *info)
        for model, u in (model_usage or {}).items():
            self.run("insert into turns values(?,?,?,?,?,?,?,?,?,?)", sid, now, account,
                     kind, model, u.get("inputTokens", 0), u.get("outputTokens", 0),
                     u.get("cacheReadInputTokens", 0), u.get("cacheCreationInputTokens", 0),
                     u.get("costUSD", 0))

    def local_usage(self, account):
        return {r["model"]: r["tokens"] for r in self.all(
            "select model, sum(output) tokens from turns where account=? and model like 'local:%' group by model", account)}

    def add_rebuild(self, sid, account, model, cause, tokens):
        self.run("insert into rebuilds values(?,?,?,?,?,?)", sid, time.time(), account, model, cause, tokens)

    def totals(self, sid=None):
        q = ("select coalesce(sum(input),0) input, coalesce(sum(output),0) output, "
             "coalesce(sum(cache_read),0) cache_read, coalesce(sum(cache_write),0) cache_write, "
             "coalesce(sum(cost),0) cost from turns ")
        return self.one(q + "where sid=?", sid) if sid else self.one(q)

    def all_totals(self):
        return {r.pop("sid"): r for r in self.all(
            "select sid, sum(input) input, sum(output) output, sum(cache_read) cache_read, "
            "sum(cache_write) cache_write, sum(cost) cost from turns group by sid")}
