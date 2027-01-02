"""A red team or swarm from the chat that asks for it, in a real browser and with made-up agents (fake_app.py). Skipped without Edge or Chrome."""
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

sync = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parent.parent
VENDOR = Path(os.environ.get("LOCALAPPDATA", "")) / "Parachute" / "vendor"
if not VENDOR.is_dir():
    pytest.skip("the browser libraries are not here", allow_module_level=True)

J = lambda d: "I looked.\n\n```json\n" + json.dumps(d) + "\n```"
SIDES = [{"name": "Enough", "goal": "GOAL-A"}, {"name": "Too small", "goal": "GOAL-B"}]
PLAN = {"title": "Local peers", "question": "Is a local model enough?", "sides": SIDES, "evidence": "A file and line", "scores": [{"name": "Proof", "what": "x"}, {"name": "Candour", "what": "y"}], "worth_it": True, "why": "WHY"}
CLAIM = lambda *c: [{"claim": x, "evidence": "a.txt:1 says so", "weight": "high"} for x in c]
ANSWERS = [
    ("You oversee a red team", J(PLAN)), ("Your side: Enough", J({"claims": CLAIM("It is quick", "It is private"), "summary": "S-A"})), ("Your side: Too small", J({"claims": CLAIM("It forgets"), "summary": "S-B"})),
    ("The other side (Too small) wrote", J({"replies": [{"to": "B1", "stance": "concede", "why": "true"}], "claims": [], "summary": "s"})),
    ("The other side (Enough) wrote", J({"replies": [{"to": "A1", "stance": "dispute", "why": "NOT-SO"}], "claims": [], "summary": "s"})),
    ("You are on the jury", J({"rulings": [{"id": "A1", "ruling": "open", "why": "w"}, {"id": "A2", "ruling": "proven", "why": "w"}, {"id": "B1", "ruling": "refuted", "why": "w"}], "scores": {"A": 6, "B": 8}, "answer": "Mostly so", "confidence": "low"})),
    ("The jury has ruled", "# REPORT-TEXT"), ("The run you suggested has finished", "AFTERWORD")]
READY = "Ready to start \u2014 awaiting your approval"


class App:
    def __init__(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.data, self.cookie = Path(tempfile.mkdtemp(prefix="parachute-panel-")), ""
        shutil.copytree(VENDOR, self.data / "vendor")
        self.env = {**os.environ, "PARACHUTE_DATA": str(self.data), "PARACHUTE_PORT": str(self.port), "PARACHUTE_PROJECTS": str(self.data / "projects")}
        self.start()
        self("GET", "/pair?code=" + self.code())
        self.cookie = self.head["Set-Cookie"].split(";")[0]

    def start(self):
        self.p = subprocess.Popen([sys.executable, str(ROOT / "tests" / "fake_app.py")], cwd=ROOT, env=self.env, stdout=open(self.data / "out.txt", "a"), stderr=subprocess.STDOUT)
        for _ in range(150):
            try:
                if self("GET", "/api/health") == {**(self.last or {}), "parachute": True}:
                    return
            except OSError:
                time.sleep(.1)
        pytest.fail((self.data / "out.txt").read_text())

    def stop(self):
        self.p.kill()
        self.p.wait()

    def __call__(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request(method, path, json.dumps(body) if body is not None else None, {"Cookie": self.cookie})
        r = c.getresponse()
        raw, self.head, self.last = r.read(), r.headers, None
        c.close()
        try:
            self.last = json.loads(raw)
        except ValueError:
            pass
        return self.last

    def code(self):
        return self("POST", "/api/launch", {"key": (self.data / "launch.key").read_text()})["code"]

    def say(self, *first, wait=.3):
        rows = [[a, b, {}, wait if len(x) < 1 else x[0]] for a, b, *x in [*first, *ANSWERS]]
        (self.data / "log.script").write_text(json.dumps(rows), "utf-8")

    def chat(self, title="A chat"):
        sid = self("POST", "/api/sessions", {"cwd": str(self.repo)})["id"]
        self("PATCH", f"/api/sessions/{sid}", {"title": title})
        return sid

    def run(self, sid, state=None, **more):
        rid = self("POST", f"/api/sessions/{sid}/runs", {"kind": "redteam", "task": "Look at a.txt", **more})["id"]
        return self.until(rid, state) if state else rid

    def until(self, rid, state):
        for _ in range(200):
            if (r := self("GET", f"/api/runs/{rid}"))["state"] == state:
                return rid
            time.sleep(.05)
        pytest.fail(f"{r['state']}: {r['why']}")


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = App()
    a.repo = tmp_path_factory.mktemp("repo")
    (a.repo / "a.txt").write_text("one\n")
    for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"], ["add", "-A"], ["commit", "-qm", "first"]):
        subprocess.run(["git", *c], cwd=a.repo, check=True)
    yield a
    a.stop()


@pytest.fixture(scope="module")
def browser():
    with sync.sync_playwright() as p:
        for channel in ("msedge", "chrome"):
            try:
                b = p.chromium.launch(channel=channel)
                break
            except sync.Error:
                continue
        else:
            pytest.skip("no Edge or Chrome")
        yield b
        b.close()


@pytest.fixture
def page(app, browser):
    """Opens a chat: page(sid), or page(sid, phone=True). Any error in the page fails the test."""
    made, errors = [], []

    def open_(sid, phone=False):
        c = browser.new_context(viewport={"width": 390, "height": 780} if phone else {"width": 1300, "height": 860}, has_touch=phone, is_mobile=phone)
        made.append(c)
        g = c.new_page()
        g.set_default_timeout(9000)
        g.on("pageerror", lambda e: errors.append(str(e)))
        g.goto(f"http://127.0.0.1:{app.port}/pair?code={app.code()}", wait_until="load")
        show(g, sid)
        return g
    yield open_
    for c in made:
        c.close()
    assert errors == []


def show(g, sid):
    g.wait_for_selector("#panes, #tabbar", state="attached")
    g.evaluate("sid => { sessionStorage.chat = sid; location.reload(); }", sid)
    g.wait_for_selector(f".msgs[data-sid='{sid}']")


def test_tablet_keyboard_keeps_chat_above_status(app, page):
    sid = app.chat()
    app.say(("history", "long reply\n\n" * 80, 0))
    g = page(sid, phone=True)
    g.set_viewport_size({"width": 1180, "height": 820})
    g.fill(".composer textarea", "history")
    g.locator(".send").click()
    g.locator(".msgs").get_by_text("long reply").first.wait_for()
    g.fill(".composer textarea", "next\nline")
    for height, expected in [(470, 470), (0, 470), (420, 420), (820, 820)]:
        g.evaluate("""height => {
            Object.defineProperty(visualViewport, 'height', {value: height, configurable: true})
            visualViewport.dispatchEvent(new Event('resize'))
        }""", height)
        g.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))")
        status = g.locator("#status").bounding_box()
        composer = g.locator(".composer textarea").bounding_box()
        assert status["y"] + status["height"] == expected
        assert composer["y"] + composer["height"] <= status["y"]


@pytest.mark.parametrize("phone", [False, True])
def test_each_way_to_attach_has_its_own_icon(app, page, phone):
    g = page(app.chat(), phone=phone)
    g.get_by_role("button", name="Add a picture or file").click()
    rows = g.locator(".menu button").count()
    icons = g.locator(".menu button .i path").evaluate_all("all => all.map(p => p.getAttribute('d'))")
    assert rows >= 4 and len(icons) == len(set(icons)) == rows


def test_only_the_updates_page_restarts_and_it_warns_first(app, page):
    sid, calls = app.chat(), []
    g = page(sid)

    def answer(route):
        r, name = route.request, route.request.url.rsplit("/", 1)[1]
        if name == "boot":                                                     # the code on disk is newer than the server
            return route.fulfill(json={**route.fetch().json(), "stale": True})
        calls.append((r.method, name))
        route.fulfill(json={"have": 1, "to": "a" * 40, "behind": 1, "new": [], "why": "", "waits": "", "agent": {}} if r.method == "GET"
                      else {"waits": "server"} if name == "update" else {})
    g.route(re.compile("/api/(boot|update|restart)$"), answer)
    g.reload()
    g.locator(".composer textarea").wait_for()
    g.wait_for_timeout(500)
    assert g.locator("#toasts").get_by_text("updated").count() == 0 and g.locator("#toasts button").count() == 0
    settings = "() => import('/js/panels.js').then(m => m.openPage('settings', 'updates'))"
    g.evaluate(settings)
    g.get_by_role("button", name="Restart", exact=True).click()                # offered here alone, and it asks with nothing at work too
    assert "No chat is working" in g.locator("dialog").inner_text()
    g.get_by_role("button", name="Cancel").click()
    g.evaluate("sid => import('/js/store.js').then(m => { m.S.sessions.get(sid).status = 'working'; })", sid)
    g.get_by_role("button", name="Check for updates").click()
    g.get_by_role("button", name="Update", exact=True).click()
    assert "1 chat is working right now" in g.locator("dialog").inner_text() and "terminals" in g.locator("dialog").inner_text()
    g.get_by_role("button", name="Cancel").click()
    assert calls == [("GET", "update")]
    g.get_by_role("button", name="Update", exact=True).click()
    g.get_by_role("button", name="Update and restart").click()
    g.get_by_text("Restarting to use the new version.").wait_for()
    assert calls == [("GET", "update"), ("POST", "update"), ("POST", "restart")]


def box(g, sid, state="", end=False):
    b = g.locator(f".msgs[data-sid='{sid}'] .runbox" + (f"[data-state={state}]" if state else ""))
    b = b.last if end else b.first
    b.wait_for()
    return b


def press(b, name):
    b.get_by_role("button", name=name, exact=True).first.click()


tabs = lambda g: g.evaluate("[...document.querySelectorAll('.view')].map(v => v.className)")


@pytest.mark.parametrize("phone", [False, True])
def test_from_an_ordinary_request_to_the_result_in_one_chat(app, page, phone):
    sid = app.chat()
    app.say(("is it enough", "CALL team_run " + json.dumps({"kind": "redteam", "task": "TASK", "why": "REASON"}) + " It is being set up.", 0))
    g = page(sid, phone)
    g.fill(".composer textarea", "is it enough")
    g.locator(".send").click()
    press(g.locator(".perm"), "Make the plan")
    b = box(g, sid, "review")
    text = b.inner_text()
    for x in (READY, "Is a local model enough?", "Enough", "GOAL-A", "Too small", "GOAL-B", "A file and line", "1 juror: Claude", "Proof, Candour", "at most 600k", "3 more agents"):
        assert x in text, x
    for x in ("Start investigation", "Edit plan", "Cancel"):
        r = b.get_by_role("button", name=x, exact=True)
        y = r.bounding_box()
        assert y["y"] + y["height"] <= g.viewport_size["height"] and y["x"] + y["width"] <= g.viewport_size["width"], x       # no scrolling to get to it
    rid = app("GET", f"/api/sessions/{sid}/runs")["runs"][0]["id"]
    assert [a for a in app("GET", f"/api/runs/{rid}")["agents"]] == ["Overseer"]                                             # nothing ran without the user
    press(b, "Start investigation")
    b = box(g, sid)
    b.locator(".rseat", has_text="Too small").wait_for()
    b.locator(".claim", has_text="It forgets").wait_for()
    b.locator(".claim summary").first.click()
    b.locator(".claim", has_text="a.txt:1 says so").wait_for()
    assert b.locator(".rseat", has_text="Juror 1").count() == 1
    done = box(g, sid, "done", end=True)
    done.locator(".md", has_text="REPORT-TEXT").wait_for()
    text = done.inner_text()
    for x in ("Completed", "Mostly so", "6.0 of 10", "8.0 of 10", "low confidence", "Supporting evidence", "Refuted", "Disagreements", "Still uncertain", "1 proven, 1 refuted, 1 open"):
        assert x in text, x
    done.locator("summary", has_text="Disagreements").click()
    done.locator(".claim", has_text="It is quick").locator("summary").last.click()
    done.get_by_text("NOT-SO").first.wait_for()
    g.get_by_text("AFTERWORD").wait_for()
    chat = g.locator(f".msgs[data-sid='{sid}']").inner_text()
    assert "run-result" not in chat and '"title"' not in chat and "You oversee" not in chat
    assert len(tabs(g)) == 1                                                                                                # all of it in this one chat
    if phone:
        assert g.evaluate("document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('.runbox')].every(x => x.getBoundingClientRect().right <= innerWidth)")
    show(g, sid)
    box(g, sid, "done", end=True).locator(".md", has_text="REPORT-TEXT").wait_for()                                          # and after a refresh


def test_one_that_waited_since_before_is_there_and_nothing_starts_by_itself(app, page):
    app.say()
    sid = app.chat()
    rid = app.run(sid, "review")
    for n in range(40):                                                                                                      # the talk went on
        app("POST", f"/api/sessions/{sid}/agents", {"jobs": [{"task": f"filler {n}"}]}) if n == 0 else None
    app.stop()
    import sqlite3
    c = sqlite3.connect(app.data / "parachute.db")                                                                           # as an older version left it
    b = json.loads(c.execute("select body from runs where id=?", (rid,)).fetchone()[0])
    b.pop("cause", None)
    c.execute("update runs set body=? where id=?", (json.dumps(b), rid))
    top = c.execute("select max(seq) from events where sid=?", (sid,)).fetchone()[0]
    c.executemany("insert into events values(?,?,?,?)", [(sid, top + n, time.time(), json.dumps({"t": "text", "text": f"Later talk {n}"})) for n in range(1, 60)])
    c.commit()
    c.close()
    app.start()
    g = page(sid)
    d = g.locator(".rundock button")                                                                                         # the panel is far above: the line over the message box says so
    d.wait_for()
    assert READY in d.inner_text() and "Local peers" in d.inner_text()
    d.click()
    b = box(g, sid, "review")
    b.get_by_role("button", name="Start investigation", exact=True).wait_for()
    sync.expect(d).to_be_hidden()
    assert g.locator(f"#side .st.asks").count() >= 1
    time.sleep(.5)
    r = app("GET", f"/api/runs/{rid}")
    assert r["state"] == "review" and list(r["agents"]) == ["Overseer"] and len(app("GET", f"/api/sessions/{sid}/runs")["runs"]) == 1


def test_a_changed_plan_is_kept_and_a_cancelled_one_comes_back(app, page):
    app.say()
    sid = app.chat()
    rid = app.run(sid, "review")
    g = page(sid)
    b = box(g, sid, "review")
    press(b, "Edit plan")
    b.get_by_label("Question", exact=True).fill("Is it REALLY enough?")
    app.stop()                                                                                                               # the link is lost and comes back: what was typed stays
    app.start()
    sync.expect(b.get_by_label("Question", exact=True)).to_have_value("Is it REALLY enough?")
    time.sleep(1.2)
    assert b.get_by_label("Question", exact=True).input_value() == "Is it REALLY enough?"
    press(b, "Save changes")
    b.locator(".rq", has_text="Is it REALLY enough?").wait_for()
    assert app("GET", f"/api/runs/{rid}")["state"] == "review"
    press(b, "Cancel")
    b = box(g, sid, "stopped")
    assert "Cancelled before it started" in b.inner_text()
    press(b, "Bring the plan back")
    b = box(g, sid, "review")
    b.locator(".rq", has_text="REALLY").wait_for()
    assert list(app("GET", f"/api/runs/{rid}")["agents"]) == ["Overseer"]


def test_pausing_stopping_and_trying_again(app, page):
    app.say(("You oversee a red team", "no json"), ("could not read your answer", "still none"), wait=.05)
    sid = app.chat()
    rid = app.run(sid, "paused")
    g = page(sid)
    b = box(g, sid, "failed")
    assert "could not be read" in b.inner_text() and "Failed" in b.inner_text() and "Retry goes on" in b.inner_text()
    app.say(("could not read your answer", J(PLAN)), wait=.05)
    press(b, "Retry")
    b = box(g, sid, "review")
    app.say(wait=6)
    press(b, "Start investigation")
    b = box(g, sid, "working")
    b.locator(".rseat", has_text="Enough").wait_for()
    assert "gathering their arguments" in b.inner_text() and re.search(r"\d+s", b.locator(".rtime").inner_text())
    press(b, "Pause")
    b = box(g, sid, "paused")
    app.say(("You were interrupted", J({"claims": CLAIM("It is quick"), "summary": "s"})), ("You are on the jury", "x", 8), wait=.05)
    press(b, "Resume")
    b = box(g, sid, "working")
    b.locator(".claim", has_text="It is quick").first.wait_for()
    b.get_by_text("The jury is deliberating").wait_for()
    press(b, "Stop")
    b = box(g, sid, "stopped")
    assert "Cancelled" in b.inner_text()
    assert app("GET", f"/api/runs/{rid}")["cause"] == "user"


def test_a_silent_agent_is_shown_as_stalled_and_can_be_restarted(app, page):
    app.say(wait=20)
    sid = app.chat()
    rid = app.run(sid)
    g = page(sid)
    b = box(g, sid, "working")
    time.sleep(.6)
    g.evaluate("""async rid => { const s = await import('/js/store.js'); s.emit('run_live', { id: rid, live: { Overseer: { tokens: 5, now: 'Bash npm test', still: Date.now() / 1000 - 200 } } }); }""", rid)
    b = box(g, sid, "stalled")
    assert re.search(r"Stalled: no sign of Overseer for 3m 2\ds", b.inner_text()) and "may be in a long step" in b.inner_text() and "Bash npm test" in b.inner_text()
    app.say(("You were interrupted", J(PLAN)), wait=.05)
    press(b, "Restart this step")
    box(g, sid, "review")


def test_an_agent_that_asks_is_answered_from_the_chat_of_the_run(app, page):
    app.say(("Your side: Enough", 'CALL Bash {"command": "echo ASKED-FOR"} ' + J({"claims": CLAIM("It is quick"), "summary": "s"})), wait=.05)
    sid = app.chat()
    app.run(sid, "review")
    g = page(sid)
    press(box(g, sid, "review"), "Start investigation")
    b = box(g, sid, "asks")
    assert "Enough needs your answer" in b.inner_text()
    card = g.locator(".view:not([hidden]) .perm", has_text="ASKED-FOR")
    card.wait_for()
    assert "From \u201cEnough\u201d, an agent of the red team" in card.inner_text()
    show(g, sid)                                                                                                             # and still after a refresh
    card = g.locator(".view:not([hidden]) .perm", has_text="ASKED-FOR")
    card.wait_for()
    press(card, "Allow")
    box(g, sid, "done", end=True)
    assert card.count() == 0 and len(tabs(g)) == 1


def test_an_agents_own_chat_is_readable_and_leads_back(app, page):
    app.say(wait=.05)
    sid = app.chat("Where it began")
    rid = app.run(sid, "review")
    g = page(app("GET", f"/api/runs/{rid}")["agents"]["Overseer"]["sid"])
    g.get_by_text("What it was asked to do").wait_for()
    text = g.locator(".view:not([hidden]) .msgs").inner_text()
    assert "I looked." in text and "Is a local model enough?" in text and "GOAL-B" in text
    assert "You oversee" not in text and "{" not in text and "```" not in text
    d = g.locator(".view:not([hidden]) .rundock button")
    d.wait_for()
    assert "Part of a red team" in d.inner_text() and READY in d.inner_text()
    d.click()
    box(g, sid, "review").get_by_role("button", name="Start investigation", exact=True).wait_for()


def test_several_at_once_in_their_own_chats(app, page):
    app.say(wait=.8)
    one, two = app.chat("First"), app.chat("Second")
    g = page(one)
    a, b = app.run(one), app.run(two)
    g.locator("#toasts .toast", has_text="Second").filter(has_text="ready").wait_for()                                       # a plan that waits elsewhere is told of
    box(g, one, "review")
    for name in ("First", "Second"):
        assert g.locator("#side .sess", has_text=name).locator(".st.asks").count() == 1, name
    g.locator("#side button", has_text="Second").first.click()
    press(box(g, two, "review"), "Start investigation")
    box(g, two, "working")
    g.locator("#side button", has_text="First").first.click()
    assert READY in box(g, one).inner_text()
    press(box(g, one, "review"), "Start investigation")
    app.until(a, "done"), app.until(b, "done")
    box(g, one, "done", end=True)
    assert g.locator(f".msgs[data-sid='{one}'] .runbox").count() == 2
    g.locator("#side button", has_text="Second").first.click()
    box(g, two, "done", end=True).locator(".md", has_text="REPORT-TEXT").wait_for()


def test_redteam_keeps_the_prompt_and_previous_messages(app, page):
    app.say(("Earlier question", "Earlier answer", 0))
    sid = app.chat()
    g = page(sid)
    g.fill(".composer textarea", "Earlier question")
    g.locator(".send").click()
    g.get_by_text("Earlier answer", exact=True).first.wait_for()
    app.say()
    prompt = "/redteam " + "Check this claim carefully. " * 3 + "Include evidence."
    g.fill(".composer textarea", prompt)
    g.keyboard.press("Enter")
    b = box(g, sid, "review")
    assert b.locator(".ut").inner_text() == prompt
    press(b, "Start investigation")
    box(g, sid, "working")
    show(g, sid)
    assert box(g, sid).locator(".ut").inner_text() == prompt
    assert "Earlier question" in g.locator(".msgs").first.inner_text()
    assert "Earlier answer" in g.locator(".msgs").first.inner_text()


def test_high_usage_before_starting_a_red_team(app, page):
    app.say()
    sid = app.chat()
    rid = app.run(sid, "review")
    g = page(sid)
    g.route("**/api/limits?fresh=1", lambda route: route.fulfill(json={"accounts": {"main": {"limits": [
        {"name": "Weekly", "used": 92}, {"name": "Expired", "used": 100, "resets": 1}]}}, "today": {}}))
    b = box(g, sid, "review")
    press(b, "Start investigation")
    question = g.locator("dialog[open]")
    assert "Weekly 92% used" in question.inner_text()
    assert "Expired" not in question.inner_text()
    press(question, "Change models")
    b.locator(".gate").wait_for()
    assert app("GET", f"/api/runs/{rid}")["state"] == "review"
    press(b, "Start investigation")
    press(question, "Cancel")
    press(b, "Start investigation")
    press(question, "Start anyway")
    box(g, sid, "working")


def test_the_form_and_a_swarm_are_in_the_chat_too(app, page):
    plan = J({"title": "Say hi", "brief": "BRIEF", "builders": [{"name": n, "approach": "way " + n} for n in ("Red", "Blue")], "checks": [{"name": "hi", "command": "findstr hi hi.txt"}], "setup": "", "criteria": ["short"], "worth_it": True, "why": "w"})
    app.say()
    rows = [["You oversee a swarm", plan, {}, .1], ["way Red", "made it", {"hi.txt": "hi red\n"}, .4], ["way Blue", "made it", {"hi.txt": "hi blue\n"}, .1], ["Check one version", J({"problems": [], "note": "fine"}), {}, .1],
            ["Compare versions", J({"pairs": [{"a": "P", "b": "Q", "better": "tie", "why": "w"}]}), {}, .1], ["did not settle", J({"winner": "Red", "why": "w"}), {}, .1], ["The best version is", "SWARM-REPORT", {}, .1]]
    (app.data / "log.script").write_text(json.dumps(rows), "utf-8")
    sid = app.chat()
    g = page(sid)
    g.fill(".composer textarea", "/swarm ")
    g.keyboard.press("Enter")
    f = g.locator(".runform")
    f.get_by_label("Task").fill("Say hi")
    f.locator("summary", has_text="Settings").click()
    f.get_by_label("Builders").fill("2")
    f.get_by_label("Builders").blur()
    press(f, "Make the plan")
    b = box(g, sid, "review")
    text = b.inner_text()
    for x in (READY, "BRIEF", "way Red", "way Blue", "findstr hi hi.txt", "without asking again", "2 judges"):
        assert x in text, x
    press(b, "Start building")
    b = box(g, sid, "done", end=True)
    b.locator(".md", has_text="SWARM-REPORT").wait_for()
    assert b.get_by_role("button", name="Use the version of Red").count() == 1 and not (app.repo / "hi.txt").exists() and len(tabs(g)) == 1


def test_minimize_usage_box_to_the_shortest_window(app, page):
    sid = app.chat()
    g = page(sid)
    future = int(time.time()) + 7200
    g.route("**/api/limits*", lambda route: route.fulfill(json={"accounts": {"main": {"plan": "max", "limits": [
        {"name": "Weekly, Sonnet", "used": 95, "resets": future},
        {"name": "Weekly", "used": 72, "resets": future},
        {"name": "Expired", "used": 100, "resets": 1},
        {"name": "5-hour", "used": 35, "resets": future}]}}, "today": {"main": {"output": 1200, "cost": 0.12}}}))
    g.reload()
    u = g.locator(".usebox")
    u.locator(".meter").nth(3).wait_for()
    assert [u.locator(".meter > span:first-child").nth(i).inner_text() for i in range(4)] == ["5-hour", "Weekly", "Weekly, Sonnet", "Expired"]
    u.get_by_role("button", name="Minimize usage").click()
    u.get_by_role("button", name="Expand usage").wait_for()
    assert u.locator(".meter").count() == 1
    assert "5-hour" in u.locator(".meter").inner_text() and "35%" in u.locator(".meter").inner_text()
    g.reload()
    u.locator(".meter").first.wait_for()
    assert u.locator(".meter").count() == 1
    u.get_by_role("button", name="Expand usage").click()
    u.locator(".meter").nth(3).wait_for()
    assert u.locator(".meter").count() == 4


def two_accounts(app):
    """A second Claude account beside Main, signed in as far as the page is told."""
    import sqlite3
    c = sqlite3.connect(app.data / "parachute.db", isolation_level=None)
    c.execute("insert or replace into kv values('accounts',?)", (json.dumps([{"id": "main", "name": "Main", "dir": ""}, {"id": "two", "name": "Work", "dir": str(app.data / "two")}]),))
    return c


def test_usage_by_plan_and_by_day(app, page):
    c, now, soon = two_accounts(app), time.time(), int(time.time()) + 2
    c.execute("create trigger quiet before insert on turns when new.model<>'sized' begin select raise(ignore); end")      # chats of other tests still end
    c.execute("delete from turns")
    c.executemany("insert into turns values('',?,?,'ask','sized',?,?,2000,30,?)", [(now, "main", 11, 1500, 1.25), (now, "two", 7, 700, .5)])
    try:
        sid = app.chat()
        g = page(sid)
        g.route("**/api/limits*", lambda r: r.fulfill(json={"accounts": {"main": {"plan": "max", "limits": [{"name": "5-hour", "used": 100, "resets": soon}]}, "two": {"plan": "pro", "limits": [{"name": "5-hour", "used": 20, "resets": soon + 9000}]}}, "today": {}}))
        g.reload()
        g.locator(".uopen").click()
        p = g.locator(".k-usage")
        p.locator(".lane .lhead", has_text="Work, Pro").wait_for()
        assert [x.split("\n")[:2] for x in p.locator(".lane .lhead").all_inner_texts()] == [["Claude", "Main, Max"], ["Claude", "Work, Pro"]]
        bar, tell = p.locator(".bars > button").last, p.locator(".bartell")
        bar.hover()
        assert "$1.75" in tell.inner_text() and "2.2k tokens out" in tell.inner_text() and "4.0k read from cache" in tell.inner_text()
        press(p, "Claude: Work")
        g.wait_for_function("() => document.querySelectorAll('.k-usage .lane').length === 1 && document.querySelector('.k-usage .kpis').innerText.includes('700')")
        p.locator(".bars > button").last.click()
        g.mouse.move(0, 0)
        assert "$0.50" in tell.inner_text() and "700 tokens out" in tell.inner_text()          # a clicked bar stays told
        press(p, "24 hours")
        g.wait_for_function("() => document.querySelectorAll('.k-usage .bars > button').length === 24")
        p.locator(".bars > button").last.hover()
        assert "700 tokens out" in tell.inner_text() and " to " in tell.locator("b").first.inner_text()
        g.wait_for_function("() => document.querySelector('.usebox .meter .num').textContent === '0%'", timeout=20000)      # the window ended: not 100% for ever
    finally:
        c.execute("delete from kv where k='accounts'")
        c.execute("drop trigger quiet")
        c.execute("delete from turns where model='sized'")
        c.close()


def test_ctrl_d_leaves_out_a_computer_that_has_unpaired_this_one(app, page):
    """Both are this app under its two names. One holds a key that no longer works, the other may look."""
    import hashlib
    import sqlite3
    c, sid = sqlite3.connect(app.data / "parachute.db", isolation_level=None), app.chat()
    c.execute("insert into devices(hash,name,created,seen,role,account) values(?,'Looks',0,0,'view','main')", (hashlib.sha256(b"looks").hexdigest(),))
    c.execute("insert into peers values('aaaaaaaa','Gone PC',?,'dead','main',1)", (f"http://127.0.0.1:{app.port}",))
    try:
        g = page(sid)
        on = lambda name: g.wait_for_function("n => document.querySelector('.dev')?.innerText.includes(n)", arg=name)
        on("Home Base")
        g.keyboard.press("Control+d")                                                              # the only one there is: the page to connect it again
        g.locator(".toast", has_text="Gone PC has unpaired this computer").wait_for()
        g.get_by_text("it has unpaired this one").wait_for()
        on("Home Base")
        c.execute("insert into peers values('bbbbbbbb','Laptop',?,'looks','main',2)", (f"http://localhost:{app.port}",))
        g.reload()
        on("Home Base")
        for name in ("Laptop", "Home Base", "Laptop"):
            g.keyboard.press("Control+d")
            on(name)
        assert g.locator(".farhead ~ .err").count() == 0
    finally:
        c.execute("delete from peers")
        c.execute("delete from devices where name='Looks'")
        c.close()


def test_accounts_share_their_chats(app, page):
    c = two_accounts(app)
    try:
        a, b = app.chat("Chat of Main"), app.chat("Chat of Work")
        app("PATCH", f"/api/sessions/{b}", {"account": "two"})
        g = page(a)
        g.route("**/api/accounts/*/use", lambda r: r.fulfill(json={"signed_in": True, "settings": {**app("GET", "/api/boot")["settings"]}}))
        rows = g.locator(".chats .sess")
        rows.filter(has_text="Chat of Work").wait_for()
        assert rows.filter(has_text="Chat of Main").count() == 1 and g.locator("#status .acct").inner_text() == "Main"
        g.keyboard.press("Control+s")
        g.locator("#status .acct", has_text="Work").wait_for()
        assert app("GET", f"/api/sessions/{a}/events")["row"]["account"] == "two" and rows.filter(has_text="Chat of Main").count() == 1
        g.keyboard.press("Control+s")
        g.locator("#status .acct", has_text="Main").wait_for()
        g.evaluate("import('/js/panels.js').then(m => m.openPage('settings', 'accounts'))")
        g.locator(".k-settings .lane.p-claude").nth(1).wait_for()
        assert g.locator(".k-settings .lane.p-claude").count() == 2
    finally:
        c.execute("delete from kv where k='accounts'")
        c.execute("update sessions set account='main'")
        c.close()


def test_agent_map_shows_function_working_on_short_summaries_and_asks_orchestrator(app, page):
    sid = app.chat("Auth audit")
    app.say(("hello", "ready", 0), ("Working on: Reading server/phone.py", "ORCHESTRATOR-STATUS: Scout is reading phone.py and Builder asked about lockout.", 0))
    g = page(sid)
    g.fill(".composer textarea", "hello")
    g.locator(".send").click()
    g.get_by_text("ready").first.wait_for()
    g.route(f"**/api/sessions/{sid}/agents", lambda route: route.fulfill(json={
        "turns": [{"prompt": "Audit auth", "ts": 10, "messages": [], "agents": [
            {"id": "a1", "parent": None, "name": "Scout", "type": "Explore", "role": "Explorer", "model": "haiku",
             "prompt": "Check cookie checks in server/phone.py", "job": "Check cookie checks in server/phone.py",
             "gives": "final", "status": "running", "start": 10, "end": None, "steps": [{"id": "s1", "name": "Read", "arg": "server/phone.py", "ok": True}],
             "report": "", "tokens": 420, "tools": 1, "task": "t1", "background": True},
            {"id": "a2", "parent": None, "name": "Login builder", "type": "general-purpose", "role": "Builder", "model": "sonnet",
             "prompt": "Add lockout after 5 bad codes", "job": "Add lockout after 5 bad codes",
             "gives": "final", "status": "completed", "start": 10, "end": 18, "steps": [{"id": "s2", "name": "Edit", "arg": "server/phone.py", "ok": True}],
             "report": "Added 5-try lockout.", "tokens": 900, "tools": 1, "task": "t2", "background": True}],
            "sent": [
                {"from": None, "to": "a1", "kind": "plan", "ts": 10, "text": "", "summary": "Check cookie checks in server/phone.py"},
                {"from": "a2", "to": "a1", "kind": "note", "ts": 12, "text": "Question: Should lockout last 15 minutes?", "summary": "Should lockout last 15 minutes?"},
                {"from": "a2", "to": None, "kind": "final", "ts": 18, "text": "", "summary": "Added 5-try lockout."}]}],
        "live": [{"task": "t1", "now": "Reading server/phone.py", "tokens": 510, "tools": 2}],
        "asking": []}))
    g.locator("button.chip", has_text="agents").click()
    panel = g.locator(".k-agents")
    panel.locator(".agent", has_text="Scout").click()
    detail = panel.locator(".adetail")
    detail.wait_for()
    txt = detail.inner_text()
    assert "Explorer \u2014 Check cookie checks in server/phone.py" in txt
    assert "Reading server/phone.py" in txt
    assert "Should lockout last 15 minutes?" in txt
    assert "a question, an answer or other news" not in txt
    panel.get_by_role("button", name="Ask orchestrator").click()
    ask_box = panel.locator(".aask")
    ask_box.get_by_label("Question for the orchestrator").fill("What is happening?")
    ask_box.get_by_role("button", name="Ask").click()
    ask_box.locator(".md", has_text="ORCHESTRATOR-STATUS").wait_for()
    # Also verify a multi-agent run map's detail window and orchestrator ask
    app.say(("Working on:", "RUN-ORCHESTRATOR: Enough and Too small finished their arguments.", 0))
    rid = app.run(sid, "review")
    g.reload()
    b = box(g, sid, "review")
    press(b, "Start investigation")
    done = box(g, sid, "done", end=True)
    done.get_by_role("tab", name="Map").click()
    done.locator(".agent", has_text="Enough").click()
    rdetail = done.locator(".adetail")
    rdetail.wait_for()
    rtxt = rdetail.inner_text()
    assert "side \u2014 GOAL-A" in rtxt and "Working on" in rtxt
    done.get_by_role("button", name="Ask orchestrator").click()
    rask = done.locator(".aask")
    rask.get_by_role("button", name="Ask").click()
    rask.locator(".md", has_text="RUN-ORCHESTRATOR").wait_for()


def test_escape_leaves_a_working_chat_alone_and_the_stop_button_ends_it(app, page):
    sid = app.chat()
    app.say(("slowly", "FINISHED", 60))
    g = page(sid)
    box, stop = g.locator(".composer textarea"), g.locator(".send[aria-label=Stop]")
    g.evaluate("() => { const send = WebSocket.prototype.send; window.sent = []; WebSocket.prototype.send = function (x) { window.sent.push(String(x)); return send.call(this, x); }; }")
    box.fill("slowly")
    box.press("Enter")
    stop.wait_for()
    for _ in range(3):
        box.press("Escape")
    g.wait_for_timeout(700)
    assert stop.is_visible() and not [x for x in g.evaluate("window.sent") if "interrupt" in x]
    stop.click()
    stop.wait_for(state="detached")
    assert [x for x in g.evaluate("window.sent") if "interrupt" in x]


def test_escape_leaves_the_message_box_and_keeps_what_was_typed(app, page):
    g = page(app.chat())
    box, inside = g.locator(".composer textarea"), "() => document.activeElement.matches('.composer textarea')"
    box.fill("a draft")
    assert g.evaluate(inside)
    g.keyboard.press("Escape")
    assert not g.evaluate(inside) and box.input_value() == "a draft"
    g.keyboard.press("i")
    assert g.evaluate(inside) and box.input_value() == "a draft"
    box.fill("/")
    g.locator(".suggest button").first.wait_for()
    g.keyboard.press("Escape")
    assert g.evaluate(inside) and not g.locator(".suggest").is_visible()
    g.keyboard.press("Escape")
    assert not g.evaluate(inside)


def test_slash_menu_and_the_list_of_commands(app, page):
    sid = app.chat()
    g = page(sid, phone=True)
    box, names = g.locator(".composer textarea"), ".suggest button span"
    box.fill("/")
    g.locator(names).first.wait_for()
    seen = g.evaluate("() => { const m = document.querySelector('.suggest').getBoundingClientRect(); return [...document.querySelectorAll('.suggest button')].filter(b => b.getBoundingClientRect().bottom <= m.bottom + 1).map(b => b.firstChild.textContent); }")
    assert {"/redteam", "/swarm", "/commands"} <= set(seen)
    box.fill("/commands")
    g.locator(".send").click()
    sheet = g.locator("dialog.help")
    sheet.get_by_text("/redteam", exact=True).wait_for()
    assert sheet.locator("kbd").all_inner_texts() == g.evaluate("async () => Object.keys((await import('/js/slash.js')).COMMANDS).map(k => '/' + k)")
    assert "nothing to recover" in sheet.locator(".hrow", has_text="/recover").last.inner_text()
    sheet.get_by_text("/swarm", exact=True).click()
    sheet.wait_for(state="detached")
    assert box.input_value() == "/swarm "


def test_a_chat_without_a_folder_says_why_a_command_is_missing(app, page):
    sid = app("POST", "/api/sessions", {"cwd": app("GET", "/api/boot")["plain"]})["id"]
    g = page(sid)
    box, names = g.locator(".composer textarea"), g.locator(".suggest button span")
    box.fill("/")
    names.first.wait_for()
    assert "/redteam" not in names.all_inner_texts() and "/commands" in names.all_inner_texts()
    box.fill("/redteam")
    g.locator(".suggest").get_by_text("A chat without a folder").wait_for()
    box.press("Enter")
    g.locator("#toasts, .toast").get_by_text("A chat without a folder").first.wait_for()
    assert box.input_value() == "/redteam"


@pytest.mark.parametrize("phone", [False, True])
def test_the_folder_picker_has_a_button_for_no_folder(app, page, phone):
    g = page(app.chat(), phone=phone)
    g.keyboard.press("Control+Shift+N")
    b = g.locator("dialog[open]").get_by_role("button", name="No folder", exact=True)
    b.wait_for()
    assert g.evaluate("() => { const d = document.querySelector('dialog[open]'); return d.scrollWidth <= d.clientWidth; }")
    with g.expect_response(lambda r: r.url.endswith("/api/sessions") and r.request.method == "POST") as r:
        b.click()
    assert r.value.json()["plain"]
