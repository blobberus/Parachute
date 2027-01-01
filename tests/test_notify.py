"""Who is told what, that push text can be read only by the phone, and that a chat goes on after a limit."""
import asyncio
import json
import time

import pytest

from server import notify, sessions, window
from server.db import Store
from server.hub import Hub


@pytest.fixture
def m(tmp_path):
    db = Store(tmp_path / "t.db")
    db.set("accounts", [{"id": "main", "name": "Main", "dir": str(tmp_path)}])
    return sessions.Manager(db, Hub(), "claude")


@pytest.fixture
def chat(m, tmp_path):
    s = m.get(m.create(tmp_path, title="Tides")["id"])
    s.write = lambda o: None
    return s


def told(c):
    out = [json.loads(c.q.get_nowait()) for _ in range(c.q.qsize())]
    return [x["body"] for x in out if x["ch"] == "notify"]


def ask(s, tool, **i):
    s.handle({"type": "control_request", "request_id": tool, "request": {"subtype": "can_use_tool", "tool_name": tool, "input": i}})


def test_only_when_nobody_is_looking(m, chat):
    c = m.hub.add("w")
    ask(chat, "Bash", command="npm test")
    assert told(c) == ["Allow Bash? npm test"]
    ask(chat, "AskUserQuestion", questions=[{"question": "Which port?"}, {"question": "Units?"}])
    assert told(c) == ["Which port? (and 1 more)"]
    c.watch, c.focus = {chat.id}, True
    ask(chat, "ExitPlanMode", plan="x")
    assert told(c) == []
    c.focus = False                                              # on screen, but the user is in another program
    chat.said = "**Done.** See [the table](a.md)\n```\ncode\n```"
    chat.handle({"type": "result", "modelUsage": {}})
    assert told(c) == ["Done. See the table"]
    m.db.set("notify", {"ask": True, "done": False, "claude": True})
    chat.handle({"type": "result", "modelUsage": {}})
    ask(chat, "Write", file_path="b.md")
    assert told(c) == ["Allow Write? b.md"]
    m.db.set("notify", {"ask": False, "done": False, "claude": False})
    assert m.notifier.tell(chat.id, "claude", "x") is False
    ask(chat, "Edit", file_path="b.md")
    assert told(c) == []


def test_a_turn_the_user_stopped_is_no_news(m, chat):
    c = m.hub.add("w")
    chat.halted = True
    chat.handle({"type": "result", "is_error": True, "result": "", "modelUsage": {}})
    assert told(c) == [] and not chat.halted


def test_push_goes_out_only_to_the_accounts_phones(m, chat, monkeypatch):
    m.db.run("insert into devices(hash,name,created,seen,account,push) values('p','Phone',0,0,'main','{}')")
    m.db.run("insert into devices(hash,name,created,seen,account,push) values('q','Phone',0,0,'two','{}')")
    sent = []

    async def push(subs, msg):
        sent.append(([s["hash"] for s in subs], msg["body"]))
    monkeypatch.setattr(m.notifier, "push", push)

    async def go():
        c = m.hub.add("w")
        m.tell(chat.id, "ask", "one")
        await asyncio.sleep(0)
        c.focus = True                                           # at the computer, in another chat
        m.tell(chat.id, "ask", "two")
        assert m.notifier.tell(chat.id, "claude", "three") is None
        await asyncio.sleep(0)
    asyncio.run(go())
    assert sent == [(["p"], "one")]


def test_a_push_that_fails_is_logged_without_the_address(m, monkeypatch, capsys):
    subs = [{"hash": h, "push": json.dumps({"endpoint": "https://web.push.apple.com/private"})} for h in "abc"]

    async def one(http, device, sub, msg):
        if device == "a":
            raise OSError("no certificate")
        return {"b": 403, "c": 201}[device]
    monkeypatch.setattr(m.notifier, "one", one)
    asyncio.run(m.notifier.push(subs, {}))
    out = capsys.readouterr().out
    assert out.count("push to web.push.apple.com") == 2 and "no certificate" in out and "403" in out and "private" not in out


def test_a_ping_the_user_asked_for_always_comes(m, chat):
    c = m.hub.add("w")
    assert "No phone" in window.call(chat, {"open": "notify", "message": "x"})
    c.watch, c.focus = {chat.id}, True
    assert "Shown in Parachute" in window.call(chat, {"open": "notify", "message": "The **tests** passed"})
    assert told(c) == ["x", "The tests passed"]
    for _ in range(window.MAX_NOTES - 2):
        window.call(chat, {"open": "notify", "message": "x"})
    with pytest.raises(ValueError):
        window.call(chat, {"open": "notify", "message": "x"})


def test_encryption_matches_the_standard():
    """The worked example of RFC 8291, section 5."""
    from cryptography.hazmat.primitives.asymmetric import ec
    own = ec.derive_private_key(int.from_bytes(notify.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    got = notify.seal(b"When I grow up, I want to be a watermelon",
                      "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg",
                      notify.unb64("DGv6ra1nlYgDCS1FRnbzlw"), own)
    assert notify.b64(got) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                               "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_only_known_push_services():
    keys = {"p256dh": notify.b64(b"\4" + b"1" * 64), "auth": notify.b64(b"1" * 16)}
    assert notify.checked({"endpoint": "https://web.push.apple.com/x", "keys": keys, "extra": 1}).keys() == {"endpoint", "keys"}
    for bad in ("http://web.push.apple.com/x", "https://127.0.0.1/x", "https://web.push.apple.com.evil.example/x", "https://web.push.apple.com@evil.example/"):
        with pytest.raises(ValueError):
            notify.checked({"endpoint": bad, "keys": keys})


def limit(s, at, text="You've hit your 5-hour limit"):
    if at:
        s.handle({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": at, "rateLimitType": "five_hour"}})
    s.handle({"type": "result", "is_error": True, "result": text, "modelUsage": {}})


def until(m, s):
    return m.db.one("select limit_until x from sessions where id=?", s.id)["x"]


def test_autocontinue(m, chat):
    sent, used = [], [100]

    async def send(text, **k):
        sent.append((text, k))
        m.db.update(chat.id, limit_until=0)
    chat.send = send

    class Limits:
        async def get(self, fresh):
            return {"main": {"limits": [{"name": "Weekly", "used": used[0], "resets": time.time() + 9000}]}}
    m.limits = Limits()
    go = lambda: asyncio.run(m.carry_on())

    limit(chat, time.time() + 600)
    assert until(m, chat) > time.time() + 500
    m.db.update(chat.id, limit_until=time.time() - 60)
    go()
    assert not sent                                              # the button is off
    m.db.update(chat.id, autocontinue=1)
    go()
    assert not sent and until(m, chat) > time.time() + 8000       # another limit still holds: wait for that one
    used[0] = 3
    go()
    assert not sent
    m.db.update(chat.id, limit_until=time.time() - 60)
    chat.status = "working"
    go()
    assert not sent
    chat.status = "idle"
    go(), go()
    assert sent == [("Continue from where you left off.", {"by": "autocontinue", "now": True})]


def test_what_counts_as_a_limit(m, chat):
    limit(chat, 0)                                               # no time given: look again later
    assert 0 < until(m, chat) - time.time() <= sessions.RECHECK
    for text in ("You've hit your monthly spend limit", "You're out of usage credits", "API Error: 500"):
        m.db.update(chat.id, limit_until=0)
        limit(chat, 0, text)
        assert until(m, chat) == 0, text
    chat.handle({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": time.time() + 99}})
    chat.handle({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}})
    chat.handle({"type": "result", "is_error": True, "result": "API Error", "modelUsage": {}})
    assert until(m, chat) == 0


def test_text_sizes_do_not_show_in_a_notification():
    from server.notify import flat
    assert flat("<font size=6>All **done**</font> <small>really</small>") == "All done really"
    assert flat("cat <b.txt > c") == "cat <b.txt > c"
