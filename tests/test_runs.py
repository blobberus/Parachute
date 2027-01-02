"""Red teams and swarms from start to end, against a stand-in for Claude (fake_provider.py) and real Git."""
import asyncio
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import web

from server import acp, app, bridge, briefs, codex, copies, providers, runs, sessions, window
from server.db import WHO, Store
from server.hub import Hub

FAKE = str(Path(__file__).with_name("fake_provider.py"))
J = lambda d: "Here it is.\n```json\n" + json.dumps(d) + "\n```"
git = lambda cwd, *a: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def m(tmp_path, monkeypatch, repo):
    data = tmp_path.parent / (tmp_path.name + "-data")
    data.mkdir()
    db, log = Store(data / "t.db"), str(data / "log")
    db.set("save_tokens", False)
    for mod in (runs, copies):
        monkeypatch.setattr(mod, "RUNS", data / "runs")
    monkeypatch.setattr(runs, "TICK", .1)
    monkeypatch.setattr(sessions.Session, "argv", lambda s, row: [sys.executable, FAKE, "claude", log])
    monkeypatch.setattr(sessions.Manager, "transcript", lambda s, row: Path(log))       # the stand-in writes none
    monkeypatch.setattr(providers, "find", lambda p: None)
    m = sessions.Manager(db, Hub(), "claude")
    m.told = []
    m.tell = lambda *a: m.told.append(a[1:])
    m.chat = m.create(str(repo), mode="manual")["id"]
    m.script = lambda *rows: Path(log + ".script").write_text(json.dumps([[*r, *([{}, 0][len(r) - 2:])] for r in rows]), "utf-8")
    m.heard = lambda: [json.loads(x)["text"] for x in Path(log).read_text("utf-8").splitlines()] if Path(log).exists() else []
    m.repo, m.data = repo, data
    return m


def play(m, go):
    async def all_():
        try:
            await asyncio.wait_for(go(), 50)
        finally:
            for s in m.open.values():
                if s.proc and s.proc.returncode is None and s.status != "idle":
                    s.stopping = True
                    s.proc.kill()                                      # closing it waits for an answer
            await m.close()
            for s in m.open.values():
                if s.reader:
                    await asyncio.wait_for(s.reader, 10)
    asyncio.run(all_())


async def until(r, *states):
    while r.b["state"] not in states:
        await asyncio.sleep(.03)
    await asyncio.sleep(.05)
    return r.b


RED = {"title": "Is it safe", "question": "Is it safe?", "sides": [{"name": "Attack", "goal": "BREAK-IT"}, {"name": "Defence", "goal": "HOLD-IT"}], "evidence": "a line", "scores": [{"name": "Proof", "what": "x"}]}
claim = lambda *c: [{"claim": x, "evidence": "a.txt:1", "weight": "high"} for x in c]


def red_script(m, *first):
    m.script(*first, ("You oversee a red team", J(RED)),
             ("Your side: Attack", J({"claims": claim("it leaks", "it is slow"), "summary": "bad"})), ("Your side: Defence", J({"claims": claim("it is tested"), "summary": "good"})),
             ("The other side (Defence) wrote", J({"replies": [{"to": "B1", "stance": "concede", "why": "true"}], "claims": [], "summary": "s"})),
             ("The other side (Attack) wrote", J({"replies": [{"to": "[A1]", "stance": "dispute", "why": "no"}, {"to": "A2", "stance": "concede", "why": "yes"}], "claims": [], "summary": "s"})),
             ("You are on the jury", J({"rulings": [{"id": "A1", "ruling": "Refuted", "why": "w"}, {"id": "A2", "ruling": "proven", "why": "w"}], "scores": {"A": 4, "B": {"Proof": 8}}, "answer": "Mostly", "confidence": "high"})),
             ("The jury has ruled", "# The report"))


def test_red_team(m):
    red_script(m)

    async def go():
        r = m.runs.new(m.chat, "redteam", "Look at a.txt")
        b = await until(r, "review", "paused")
        assert b["state"] == "review", b["why"]
        assert [a["name"] for a in b["agents"].values()] == ["Overseer"]              # nothing else starts before the user agrees
        v = r.view()                                                                  # the map draws who is still to come from these
        assert [s["name"] for s in v["plan"]["sides"]] == ["Attack", "Defence"] and v["cast"]["Jury"] and v["base"]["provider"] and v["options"]["jury"] == "fresh"
        await m.runs.act(r.id, {"do": "start", "plan": {"sides": [{"goal": "BREAK-IT harder"}, {}]}, "options": {"rounds": 3}})
        b = await until(r, "done", "paused")
        assert b["state"] == "done", b["why"]
        assert {c["id"]: c["ruling"] for c in b["claims"]} == {"A1": "refuted", "A2": "proven", "B1": "open"}
        assert [x["stance"] for x in b["claims"][0]["replies"]] == ["dispute", "dispute"]
        assert b["report"] == "# The report" and b["verdicts"][0]["scores"] == {"A": 4, "B": 8}
        assert any("BREAK-IT harder" in t for t in m.heard())
        where = {n: a["sid"] for n, a in b["agents"].items()}
        assert Path(m.db.one("select cwd from sessions where id=?", where["Attack"])["cwd"]).is_relative_to(m.data / "runs")
        ends = [e for e in m.db.events(m.chat) if e["t"] == "run"]
        assert len(ends) == 2 and "1 of 3 claims proven" in ends[1]["text"]
        assert "done" in [t[0] for t in m.told]
        listed = {v["id"]: v["run"] for v in m.views()}
        assert listed[m.chat] == "" and listed[where["Attack"]] == r.id
        await m.runs.drop(r.id)
        assert not (m.data / "runs" / r.id).exists() and len(m.views()) == 1
        assert len(git(m.repo, "worktree", "list").splitlines()) == 1
    play(m, go)


def test_a_bad_answer_is_asked_for_again_and_a_dead_end_can_be_resumed(m):
    red_script(m, ("Parachute could not read your answer", "still no"), ("You oversee a red team", "no json here"))

    async def go():
        r = m.runs.new(m.chat, "redteam", "x")
        b = await until(r, "review", "paused")
        assert b["state"] == "paused" and "could not be read" in b["why"] and b["cause"] == "failed"
        assert sum("could not read" in t for t in m.heard()) == 2
        red_script(m)
        await m.runs.act(r.id, {"do": "resume"})
        assert (await until(r, "review", "paused"))["state"] == "paused"              # it goes on in the same chat, where the stand-in knows no answer
    play(m, go)


def swarm_plan(*names, checks=(), setup=""):
    return J({"title": "Say hi", "brief": "BRIEF", "builders": [{"name": n, "approach": "way " + n} for n in names], "checks": [{"name": c[:6], "command": c} for c in checks],
              "setup": setup, "criteria": ["short"]})


OK = J({"verdict": "pass", "problems": [], "note": "fine"})


def test_swarm_picks_a_version_and_leaves_the_folder_alone(m):
    (m.repo / "new.txt").write_text("not committed\n")                # what is not committed yet belongs to the work
    (m.repo / "a.txt").write_text("two\n")
    before = git(m.repo, "status", "--porcelain")
    m.script(("You oversee a swarm", swarm_plan("Red", "Blue", "Grey", checks=["findstr two a.txt", "findstr hi hi.txt"])),
             ("way Red", "made it", {"hi.txt": "hi from red\n"}), ("way Blue", "broke it", {"hi.txt": "hi\n", "a.txt": "gone\n"}), ("way Grey", "made it too", {"hi.txt": "hi from grey\n"}),
             ("Your version was checked", "could not"), ("Check one version", OK),
             ("Compare versions", J({"pairs": [{"a": "P", "b": "Q", "better": "P", "why": "w"}], "notes": {}})),
             ("The judges did not settle", J({"winner": "grey", "why": "w"})), ("The best version is Grey", "REPORT"))

    async def go():
        r = m.runs.new(m.chat, "swarm", "Say hi")
        b = await until(r, "review", "paused")
        assert b["state"] == "review", b["why"]
        await m.runs.act(r.id, {"do": "start"})
        b = await until(r, "done", "paused")
        assert b["state"] == "done", b["why"]
        vs = b["versions"]
        assert {n: v["state"] for n, v in vs.items()} == {"Red": "ready", "Blue": "broken", "Grey": "ready"}
        assert [(c["before"], c["ok"]) for c in vs["Blue"]["checks"]] == [(True, False), (False, True)]
        assert vs["Red"]["wins"] == vs["Grey"]["wins"] == 1                            # each judge liked the one it saw first
        assert b["winner"] == "Grey" and b["report"] == "REPORT"
        assert [f["path"] for f in vs["Red"]["files"]] == ["hi.txt"]
        assert sum("Your version was checked" in t for t in m.heard()) == 1
        judged = next(t for t in m.heard() if "Compare versions" in t)
        assert "way Red" not in judged and "Blue" not in judged
        assert git(m.repo, "status", "--porcelain") == before and not (m.repo / "hi.txt").exists()
        assert git(m.repo, "log", "--oneline").count("\n") == 1
        assert "+hi from red" in await m.runs.diff(r.id, "Red")
        v = await m.runs.act(r.id, {"do": "branch", "who": "Red"})
        assert "hi from red" in git(m.repo, "show", v["versions"]["Red"]["branch"] + ":hi.txt")
        await m.runs.act(r.id, {"do": "apply", "who": "Grey"})
        assert (m.repo / "hi.txt").read_text() == "hi from grey\n" and (m.repo / "a.txt").read_text() == "two\n"
        with pytest.raises(ValueError):
            await m.runs.act(r.id, {"do": "apply", "who": "Red"})
        await m.runs.drop(r.id)
        assert (m.repo / "hi.txt").exists() and "swarm/" in git(m.repo, "branch")
    play(m, go)


def test_a_builder_that_fails_or_does_nothing_does_not_stop_the_rest(m):
    m.script(("You oversee a swarm", swarm_plan("Red", "Blue", "Grey")), ("way Red", "FAIL"), ("way Blue", "nothing to do"), ("way Grey", "ok", {"hi.txt": "hi\n"}),
             ("Check one version", J({"problems": [{"level": "MUST", "what": "typo"}]})), ("Your version was checked", "fixed", {"hi.txt": "hi!\n"}), ("The best version is Grey", "REPORT"))

    async def go():
        r = m.runs.new(m.chat, "swarm", "Say hi")
        await until(r, "review", "paused")
        await m.runs.act(r.id, {"do": "start"})
        b = await until(r, "done", "paused")
        assert b["state"] == "done", b["why"]
        assert {n: v["state"] for n, v in b["versions"].items()} == {"Red": "lost", "Blue": "empty", "Grey": "ready"}
        assert sum("Nothing in your copy has changed" in t for t in m.heard()) == 1
        assert "+hi!" in await m.runs.diff(r.id, "Grey")
        assert b["agents"]["Red"]["error"] == "It broke" and "votes" not in b
    play(m, go)


def test_pause_restart_and_resume_do_not_repeat_what_is_done(m):
    m.script(("You oversee a swarm", swarm_plan("Red", "Blue")), ("way Red", "ok", {"hi.txt": "hi\n"}), ("way Blue", "slow", {}, 30),
             ("You were interrupted", "ok", {"hi.txt": "hello\n"}), ("Check one version", OK),
             ("Compare versions", J({"pairs": [{"a": "P", "b": "Q", "better": "tie", "why": "w"}]})), ("did not settle", J({"winner": "Red", "why": "w"})), ("The best version is", "REPORT"))

    async def go():
        r = m.runs.new(m.chat, "swarm", "Say hi", {"builders": 2})
        await until(r, "review", "paused")
        await m.runs.act(r.id, {"do": "start"})
        while "review Red 1" not in r.b["done"]:
            await asyncio.sleep(.03)
        m.db.run("update runs set body=? where id=?", json.dumps({**r.b, "state": "working"}), r.id)       # as a crash would leave it
        r.task.cancel()
        await asyncio.wait([r.task])
        blue = m.get(r.b["agents"]["Blue"]["sid"])
        blue.proc.kill()
        await blue.reader
        m.runs = runs.Runs(m)
        r = m.runs.get(r.id)
        assert r.b["state"] == "paused" and "restarted" in r.b["why"] and r.b["cause"] == "restart"
        await m.runs.act(r.id, {"do": "resume"})
        b = await until(r, "done", "paused")
        assert b["state"] == "done", b["why"]
        assert sum("way Red" in t for t in m.heard()) == 1 and "+hello" in await m.runs.diff(r.id, "Blue")
    play(m, go)


def test_the_monitor_nudges_then_stops_and_the_budget_pauses(m, monkeypatch):
    m.script(("You oversee a swarm", swarm_plan("Red", "Blue")), ("way", "slow", {}, 30))
    answers = [{"state": "nudge", "why": "w", "say": "Try another way"}, {"state": "stop", "why": "pointless", "say": ""}]
    monkeypatch.setattr(runs.Run, "judge", lambda s, a, why, steps: asyncio.sleep(0, answers.pop(0)))

    async def go():
        r = m.runs.new(m.chat, "swarm", "Say hi", {"builders": 2})
        await until(r, "review", "paused")
        await m.runs.act(r.id, {"do": "start"})
        while r.b["agents"].get("Red", {}).get("status") != "working" or "Red" not in r.seen:
            await asyncio.sleep(.03)
        s = m.get(r.b["agents"]["Red"]["sid"])
        for turn in range(2):
            for _ in range(runs.SAME):
                s.record(t="tool", id="x", name="Bash", input={"command": "npm test"}, parent=None)
            while len(answers) > 1 - turn:
                await asyncio.sleep(.03)
        await asyncio.sleep(.2)
        assert r.b["agents"]["Red"]["status"] == "stopped" and "pointless" in r.b["agents"]["Red"]["error"]
        assert r.b["agents"]["Blue"]["status"] == "working"
        assert [x["text"] for x in r.b["sent"] if x["from"] == "Monitor"] == ["Try another way"]
        m.get(r.b["agents"]["Blue"]["sid"]).stored = 10 ** 8
        b = await until(r, "paused")
        assert "budget" in b["why"] and b["cause"] == "budget"
    play(m, go)


def test_a_folder_without_git(m, tmp_path):
    d = tmp_path.parent / (tmp_path.name + "-plain")
    (d / "sub").mkdir(parents=True)
    (d / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    (d / "raw.bin").write_bytes(bytes(range(256)))

    async def go():
        g = await copies.start(m.data / "runs" / "x", d)
        assert g["private"] and sorted(os.listdir(d)) == ["a.txt", "raw.bin", "sub"]
        at = Path(await copies.add(g, "b1"))
        assert (at / "a.txt").read_bytes() == b"one\r\ntwo\r\n"
        assert (await copies.harvest(g, "b1"))["files"] == []
        (at / "a.txt").write_bytes(b"one\r\n2\r\n")
        (at / "raw.bin").write_bytes(bytes(range(255, -1, -1)))
        (at / "node_modules").mkdir()
        (at / "node_modules" / "x.js").write_text("x")
        v = await copies.harvest(g, "b1")
        assert [f["path"] for f in v["files"]] == ["a.txt", "raw.bin"]
        await copies.apply(g, "b1")
        assert (d / "a.txt").read_bytes() == b"one\r\n2\r\n" and (d / "raw.bin").read_bytes()[0] == 255
        with pytest.raises(ValueError):                                # it is in already
            await copies.apply(g, "b1")
        with pytest.raises(ValueError):
            await copies.branch(g, "x", v["commit"])
        await copies.drop(m.data / "runs" / "x", g)
        assert not (m.data / "runs" / "x").exists() and (d / "a.txt").exists()
    play(m, go)


def test_line_ends_and_a_folder_inside_the_repository(m):
    git(m.repo, "config", "core.autocrlf", "true")
    (m.repo / "in").mkdir()
    (m.repo / "in" / "w.txt").write_bytes(b"a\r\nb\r\n")
    git(m.repo, "add", "-A")
    git(m.repo, "commit", "-qm", "w")

    async def go():
        g = await copies.start(m.data / "runs" / "y", m.repo / "in")
        at = Path(await copies.add(g, "b1"))
        assert at.name == "in" and g["base"] == git(m.repo, "rev-parse", "HEAD").strip()
        (at / "w.txt").write_bytes(b"a\r\nB\r\n")
        await copies.harvest(g, "b1")
        await copies.apply(g, "b1")
        assert (m.repo / "in" / "w.txt").read_bytes() == b"a\r\nB\r\n"
        assert git(m.repo, "diff", "--cached") == ""
    play(m, go)


def test_removing_copies_does_not_follow_a_link_out_of_them(m, tmp_path):
    out = tmp_path.parent / (tmp_path.name + "-out")
    out.mkdir()
    (out / "keep.txt").write_text("x")

    async def go():
        g = await copies.start(m.data / "runs" / "z", m.repo)
        at = await copies.add(g, "b1")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(Path(at) / "link"), str(out)], check=True, capture_output=True)
        await copies.drop(m.data / "runs" / "z", g)
        assert (out / "keep.txt").exists() and not Path(at).exists()
        await copies.drop(out)                                         # not a run
        assert out.exists()
    play(m, go)


def test_agents_keep_to_their_copy(m):
    async def go():
        m.script(("x", "y"))
        r = m.runs.new(m.chat, "swarm", "x")
        r.b["git"] = {"home": str(m.data / "runs" / r.id), "root": str(m.repo), "private": False}
        here = m.data / "runs" / r.id / "b1" / "in"
        here.mkdir(parents=True)
        row = lambda a: m.db.one("select * from sessions where id=?", a["sid"])
        b, c = row(r.agent("B", "builder", "work", str(here), 1)), row(r.agent("C", "jury", "read", str(here), 1))
        no = lambda row, tool, **i: m.runs.fence(row, {"tool_name": tool, "tool_input": i, "cwd": str(here)})
        assert no(b, "Write", file_path=str(here / "x")) is None and no(b, "Edit", file_path="..\\y") is None        # the copy is the whole repository
        assert no(b, "Write", file_path=str(m.repo / "a.txt"))[0] == "deny" and no(b, "Write", file_path="..\\..\\b2\\x")[0] == "deny"
        assert no(c, "Write", file_path=str(here / "x"))[0] == "deny"
        assert no(b, "Bash", command=f"cd '{m.repo}' && ls")[0] == "deny" and no(b, "Bash", command="npm test") is None
        assert no(b, "Bash", command="cat /" + str(m.repo).replace(":", "").replace("\\", "/") + "/a.txt")[0] == "deny"
        assert b["mode"] == "acceptEdits" and c["mode"] == "manual"
        assert m.runs.argv(b)[1] == runs.TOOLS["work"] and "--strict-mcp-config" in m.runs.argv(c)
        assert window.tools(m.get(b["id"])) == []
        await r.pause()
    play(m, go)


def test_claude_suggests_and_the_user_decides(m):
    async def go():
        m.script(("x", "y"))
        s = m.get(m.chat)
        assert [t["name"] for t in window.tools(s)] == ["window", "team_run"]
        call = {"kind": "redteam", "task": "Is the plan sound", "why": "It is hard to undo"}

        async def press(allow, msg=""):
            while not s.perms:
                await asyncio.sleep(.01)
            (p,) = s.perms.values()
            assert p["tool"] == runs.FULL and p["suggestions"] == [] and p["input"]["why"] == "It is hard to undo"
            s.answer(p["rid"], allow, msg)
        said, _ = await asyncio.gather(runs.suggest(s, call), press(False))
        assert "does not want" in said and not m.runs.of(m.chat)
        with pytest.raises(ValueError, match="already"):               # once, until the user writes again
            await runs.suggest(s, call)
        s.offered = False
        said, _ = await asyncio.gather(runs.suggest(s, call), press(True))
        assert "agreed" in said and m.runs.of(m.chat)[0]["kind"] == "redteam"
        r = m.runs.get(m.runs.of(m.chat)[0]["id"])
        assert r.b["asked_by"] == "agent" and r.b["context"] == ""
        with pytest.raises(ValueError, match="still working"):
            m.runs.new(m.chat, "swarm", "x")
        s.offered, s.auto = False, True
        with pytest.raises(ValueError, match="Only the user"):
            await runs.suggest(s, call)
        m.db.set("offer_runs", False)
        assert [t["name"] for t in window.tools(s)] == ["window"]
        await r.pause()
    play(m, go)


def test_options_and_casting(m):
    o = m.runs.options("swarm", {"builders": 99, "budget": 1})
    assert o["builders"] == 5 and o["budget"] == 50_000
    for bad in ({"nope": 1}, {"builders": "3"}, {"mode": "bypassPermissions"}):
        with pytest.raises(ValueError):
            m.runs.options("swarm", bad)
    row = m.db.one("select * from sessions where id=?", m.chat)
    assert [x["provider"] for x in m.runs.cast("redteam", row)["Jury"]] == ["claude"]
    m.providers.known = {"chatgpt": {"ready": True, "models": [{"value": "gpt", "displayName": "G"}]}}
    assert [x["provider"] for x in m.runs.cast("redteam", row)["Jury"]] == ["claude", "chatgpt"]
    with pytest.raises(ValueError):
        m.runs.casting({"provider": "gemini"})


def test_reading_answers():
    assert briefs.block('x\n```json\n{"a": 1}\n```\nthen\n```json\n{"a": 2}\n```')["a"] == 2
    assert briefs.block('so {"a": {"b": 1}} done')["a"] == {"b": 1}
    for bad in ("nothing", "```json\n{oops}\n```", "[1]"):
        with pytest.raises(ValueError):
            briefs.block(bad)
    with pytest.raises(ValueError, match="P and R|Q and R"):
        briefs.read_judge(["P", "Q", "R"])(J({"pairs": [{"a": "P", "b": "Q", "better": "P", "why": "w"}]}))
    assert briefs.read_monitor('{"state": "Stop", "why": "x"}')["state"] == "stop"
    with pytest.raises(ValueError, match="no claim"):
        briefs.read_first(J({"claims": [], "summary": "could not look"}))
    assert briefs.read_side(J({"claims": [{"claim": "c", "evidence": "e", "weight": "HIGH"}]}))["claims"][0]["weight"] == "high"


def test_the_page_can_ask_for_all_of_it(api, repo):
    sid = api("POST", "/api/sessions", {"cwd": str(repo)}).json["id"]
    f = api("GET", f"/api/sessions/{sid}/runs").json
    assert f["folders"] == [{"path": str(repo), "repo": True}] and f["runs"] == [] and f["defaults"]["swarm"]["builders"] == 3
    assert api("POST", f"/api/sessions/{sid}/runs", {"kind": "redteam", "task": " "}).status == 400
    assert api("POST", f"/api/sessions/{sid}/runs", {"kind": "army", "task": "x"}).status == 400
    assert api("GET", "/api/runs/nope").status == 404
    assert api("DELETE", f"/api/sessions/{sid}").status == 200


def test_a_chat_without_a_folder_or_with_folder_limits_gets_no_run(m, tmp_path, monkeypatch):
    for name in ("is_plain", "restricted"):
        with monkeypatch.context() as k:
            k.setattr(runs.projects, name, lambda p: True)
            assert [t["name"] for t in window.tools(m.get(m.chat))] == ["window"]
            with pytest.raises(ValueError, match="folder"):
                m.runs.new(m.chat, "swarm", "x")
    assert not m.runs.of(m.chat)


def test_agents_that_only_read_are_held_to_it_without_asking(m):
    async def go():
        m.script(("x", "y"))
        r = m.runs.new(m.chat, "swarm", "x")
        await r.pause()
        for tools in ("read", "work"):
            a = r.agent(tools, tools, tools, m.repo, 0)
            assert m.runs.reads(m.get(a["sid"]).row) == (tools == "read")
        assert not m.runs.reads(m.get(m.chat).row)
    play(m, go)
    b = codex.Codex({"model": "", "effort": "", "mode": "manual", "reads": True, "tools": [], "cwd": "C:\\work"})
    assert b.allowed() == ("untrusted", "user", "read-only")
    b.put, b.ask = (said := []).append, lambda *a: pytest.fail("the user was asked")
    b.asked(1, "item/commandExecution/requestApproval", {"threadId": "t", "itemId": "i", "command": "del a"})
    assert said == [{"id": 1, "result": {"decision": "decline"}}]
    g, said = acp.Gemini({"model": "", "effort": "", "mode": "manual", "reads": True, "tools": [], "cwd": "C:\\work"}), []
    g.answer, g.ask = (lambda its, kind, p, r: said.append(r)), lambda *a: pytest.fail("the user was asked")
    for kind in ("read", "search", "edit", "execute", "delete"):
        g.asked(1, "session/request_permission", {"options": [], "toolCall": {"toolCallId": kind, "kind": kind, "title": "t", "locations": [{"path": "a"}]}})
    assert [bool(x) for x in said] == [True, True, False, False, False]


def test_what_running_leaves_behind_is_not_part_of_a_version(m):
    async def go():
        g = await copies.start(m.data / "runs" / "x", m.repo)
        at = Path(await copies.add(g, "b1"))
        for p in ("__pycache__/a.pyc", "deep/__pycache__/b.pyc", "node_modules/x/i.js", "deep/real.py"):
            (at / p).parent.mkdir(parents=True, exist_ok=True)
            (at / p).write_text("x")
        assert [f["path"] for f in (await copies.harvest(g, "b1"))["files"]] == ["deep/real.py"]
        await copies.drop(m.data / "runs" / "x", g)
    play(m, go)


PS = lambda cmd: shlex.join(["C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe", "-NoProfile", "-Command", cmd])      # as Codex reports it
IN = "C:\\work\\copy"


@pytest.mark.parametrize("cmd", [
    "Get-Content -LiteralPath slug.py; Get-Content -LiteralPath test_slug.py", "Get-ChildItem -Force | Select-Object -ExpandProperty Name", "gc a.py,b.py", "Get-Content -Path:a.py -TotalCount 20",
    "Get-Content C:\\work\\copy\\sub\\a.py", "Get-Content \"a b.py\"", "Select-String -Path a.py -Pattern '^def \\w+(x)$'", "rg -n 'a|b' sub", "git diff HEAD --stat", "git log --oneline -5", "git show HEAD:a.py",
    "git status --short\ngit diff"])
def test_what_only_reads_is_let_through(cmd):
    assert bridge.looks(PS(cmd), IN)


@pytest.mark.parametrize("cmd", [
    "Set-Content a x", "Get-Content a > b", "gc a; del b", "gc a && del b", "gc a | Out-File b", "gc $(del b)", "gc \"$(del b)\"", "ls | % { del b }", "ls | ForEach-Object { del b }", "& git diff", "python a.py", "./rg x", "",
    "gc ..\\a", "gc sub/../../a", "gc C:\\work\\copy2\\a", "gc C:\\Users\\x\\.ssh\\id", "gc \\\\srv\\a", "gc /a", "gc ~/a", "gc env:PATH", "gc -Path:C:\\a", "gc a,C:\\b", "gc C:a", "gc -Wait a", "gc \u2018a\u2019; del b", "gc \"a\u201d; del b; \u201cb\"",
    "git -c core.pager=x log", "git push", "git diff --output=a", "git diff --outp=a", "git diff \"--out\"put=a", "git diff --ext-diff", "git grep -O x", "git grep -nOless x", "git diff --no-index C:\\a b", "git checkout .", "rg --pre x y", "rg --pre=x y",
    "gc a `; del b", "gc a # b", "Select-Object @{n=1}", "git diff --% x", "gc a\ndel b"])
def test_what_might_do_more_is_not(cmd):
    assert not bridge.looks(PS(cmd), IN)


def test_only_powershell_is_read_that_way():
    for shell in (["C:\\work\\copy\\powershell.exe"], ["C:\\Windows\\..\\work\\powershell.exe"], ["x.exe", "powershell.exe"], ["powershell.exe", "-File", "a.ps1"], ["cmd.exe"], ["bash"]):
        assert not bridge.looks(shlex.join([*shell, "-Command", "ls"]), IN)
    assert bridge.looks("powershell.exe -NoProfile -Command 'ls'", IN) and bridge.looks("pwsh -Command ls", IN)
    for line in ("", None, "ls", "pwsh -Command", "pwsh -EncodedCommand ls", "pwsh -Command ls; x", "pwsh -Command 'ls"):
        assert not bridge.looks(line, IN)


def test_a_plan_waits_is_changed_and_only_the_user_starts_it(m):
    red_script(m)

    async def go():
        r = m.runs.new(m.chat, "redteam", "Look at a.txt")
        assert m.view(m.chat)["reviews"] == 0
        await until(r, "review", "paused")
        assert m.view(m.chat)["reviews"] == 1 and [x["state"] for x in m.runs.of(m.chat)] == ["review"]      # what the chat and the sidebar go by
        v = await m.runs.act(r.id, {"do": "edit", "plan": {"question": "Is it very safe?", "sides": [{"goal": "HARDER"}, {}]}, "options": {"rounds": 1}})
        assert v["state"] == "review" and v["plan"]["question"] == "Is it very safe?" and v["options"]["rounds"] == 1
        assert [a["name"] for a in r.b["agents"].values()] == ["Overseer"] and not r.b.get("approved")
        again = runs.Runs(m)                                           # a restart keeps the change, and starts nothing
        assert again.waits == {r.id: m.chat}
        b = again.get(r.id).b
        assert b["state"] == "review" and b["plan"]["sides"][0]["goal"] == "HARDER"
        v = await m.runs.act(r.id, {"do": "stop"})
        assert v["state"] == "stopped" and v["cause"] == "user" and m.view(m.chat)["reviews"] == 0
        with pytest.raises(ValueError):
            await m.runs.act(r.id, {"do": "edit", "plan": {}})
        heard = len(m.heard())
        await m.runs.act(r.id, {"do": "resume"})                       # one that was called off comes back as a plan, not as work
        b = await until(r, "review", "paused", "done")
        assert b["state"] == "review" and len(m.heard()) == heard and m.view(m.chat)["reviews"] == 1
        await m.runs.act(r.id, {"do": "start"})
        b = await until(r, "done", "paused")
        assert b["state"] == "done", b["why"]
        assert any("Your goal: HARDER" in t for t in m.heard()) and m.view(m.chat)["reviews"] == 0
    play(m, go)


def test_an_agent_without_a_sign_is_told_from_one_at_work(m, monkeypatch):
    m.script(("You oversee a red team", "slow", {}, 30))
    monkeypatch.setattr(runs.Run, "judge", lambda s, a, why, steps: asyncio.sleep(0, {"state": "fine", "why": "", "say": ""}))

    async def go():
        r = m.runs.new(m.chat, "redteam", "x")
        while not r.live.get("Overseer"):
            await asyncio.sleep(.03)
        s = m.get(r.b["agents"]["Overseer"]["sid"])
        assert r.live["Overseer"]["still"] == 0
        s.last = old = s.last - runs.STILL - 5
        while not r.live["Overseer"]["still"]:
            await asyncio.sleep(.03)
        assert r.view()["live"]["Overseer"]["still"] == old
        s.last = old = s.last - runs.SILENT
        while not any("No sign of it" in x["text"] for x in r.b["log"]):
            await asyncio.sleep(.03)
        await asyncio.sleep(.5)
        assert r.live["Overseer"]["still"] == old                      # the monitor having looked is no sign of life
        s.last += 1
        await asyncio.sleep(.5)
        assert r.live["Overseer"]["still"] == 0
        await r.pause()
        assert r.b["cause"] == "user"
    play(m, go)


def test_a_run_is_seen_by_its_account_only(m):
    red_script(m)
    ask = lambda rid: app.its_run(SimpleNamespace(app={"mgr": m}, match_info={"id": rid}))
    own, other, window_ = (m.hub.add(object(), a) for a in ("main", "two", ""))

    async def go():
        r = m.runs.new(m.chat, "redteam", "x")
        await until(r, "review", "paused")
        await asyncio.sleep(.3)
        said = lambda c: [x for x in map(json.loads, c.q._queue) if x["ch"] in ("run", "run_live", "session", "row")]
        assert [x["run"]["state"] for x in said(own) if x["ch"] == "run"][-1] == "review" == [x["run"]["state"] for x in said(window_) if x["ch"] == "run"][-1]
        assert said(other) == []
        for who, there in (("", True), ("main", True), ("two", False)):
            was = WHO.set(who)
            try:
                assert ask(r.id) is r if there else pytest.raises(web.HTTPNotFound, ask, r.id)
            finally:
                WHO.reset(was)
    play(m, go)


def test_a_chat_tells_which_runs_it_has(api, repo):
    sid = api("POST", "/api/sessions", {"cwd": str(repo)}).json["id"]
    assert api("GET", f"/api/sessions/{sid}/events").json["runs"] == []
