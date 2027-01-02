"""Web reach. YouTube itself is not asked: what it answers is stood in for."""
import asyncio
from types import SimpleNamespace as N

import pytest

from server import captions_child, reach, window
from server.config import DEFAULTS
from server.sessions import Session

LINES = [[i * 10, f"word{i} about gradient" if i == 9 else f"word{i}"] for i in range(30)]
VIDEO = {"title": "T", "channel": "C", "seconds": 300, "languages": ["en"], "lang": "en", "human": True, "lines": LINES}


@pytest.mark.parametrize("s", ["dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3", "youtu.be/dQw4w9WgXcQ?si=x", "https://m.youtube.com/shorts/dQw4w9WgXcQ"])
def test_links(s):
    assert reach.video_id(s) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("s", ["", None, "--exec=calc", "https://evil.com/watch?v=dQw4w9WgXcQ", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
                               "file:///watch?v=dQw4w9WgXcQ", "https://www.youtube.com/playlist?list=PL123", "https://youtu.be/"])
def test_anything_else_is_refused(s):
    with pytest.raises(ValueError):
        reach.video_id(s)


def test_pages_and_finding(monkeypatch):
    whole = reach.show(VIDEO)
    assert "[0:00] word0 word1 word2" in whole and "word29" in whole and "To go on" not in whole
    found = reach.show(VIDEO, find="About  Gradient")
    assert "1 of 10 passages" in found and "word9" in found and "word0 " not in found
    assert "word2 word3" not in whole and "word2" in reach.show(VIDEO, find="word2 word3")      # over the edge of a passage
    assert "is not in them" in reach.show(VIDEO, find="nothing")
    monkeypatch.setattr(reach, "PAGE", 60)
    seen, start = "", 0
    while True:                                    # following the pages shows every caption once
        page = reach.show(VIDEO, start=start)
        seen += page
        if "start=" not in page:
            break
        start = int(page.split("start=")[1].rstrip("]"))
    assert all(seen.split().count(f"word{i}") == 1 for i in range(30))
    assert "no captions" in reach.show({**VIDEO, "lines": [], "languages": []})


def test_the_videos_own_language_comes_first():
    a, b = [{"ext": "json3", "url": "a"}], [{"ext": "json3", "url": "b"}]
    pick = captions_child.pick
    assert pick({"language": "de", "subtitles": {"en": a, "de": b}}, "") == (b, "de", True)
    assert pick({"subtitles": {"live_chat": a}, "automatic_captions": {"af": a, "fr-orig": b, "fr": a}}, "") == (b, "fr", False)
    assert pick({"subtitles": {"pt-BR": a}}, "pt") == (a, "pt-BR", True)
    assert pick({"subtitles": {"en": a}}, "es") == (None, "", False)
    assert captions_child.lines([{"tStartMs": 1500, "segs": [{"utf8": "a\n"}, {"utf8": "b"}]}, {"tStartMs": 2000}]) == [[1, "a b"]]


@pytest.fixture
def chat(monkeypatch):
    s = Session.__new__(Session)
    sent, db = [], dict(DEFAULTS)
    row = {"account": "main", "reach": "ask"}
    s.id, s.perms, s.consents, s.turn, s.status = "s", {}, {}, True, "working"
    s.m = N(db=N(get=lambda k, a="": db[k], update=lambda i, **k: row.update(k)), hub=N(send=lambda **k: sent.append(k)), tell=lambda *a: None, push_session=lambda i: None)
    monkeypatch.setattr(Session, "row", property(lambda self: row))
    monkeypatch.setattr(Session, "set_status", lambda self, x: setattr(self, "status", x))

    async def read(video, lang):
        return VIDEO
    monkeypatch.setattr(reach, "read", read)
    return N(s=s, db=db, row=row, sent=sent)


CALL = {"id": 1, "method": "tools/call", "params": {"name": reach.NAME, "arguments": {"video": "dQw4w9WgXcQ"}}}


def test_off_by_default_and_the_setting_rules(chat):
    assert DEFAULTS["reach"] == "off"
    chat.row["reach"] = "auto"
    chat.db["offer_runs"] = False
    assert window.tools(chat.s) == [window.TOOL]
    assert "off in this chat" in asyncio.run(window.later(chat.s, CALL))["result"]["content"][0]["text"]
    chat.db["reach"] = "ask"
    assert window.tools(chat.s) == [window.TOOL, reach.TOOL]
    for v in ("", "off", "nonsense"):
        chat.row["reach"] = v
        assert window.tools(chat.s) == [window.TOOL]


@pytest.mark.parametrize("how", ["allow", "always", "deny", "stop"])
def test_asking(chat, how):
    chat.db["reach"] = "ask"

    async def go():
        t = asyncio.ensure_future(window.later(chat.s, CALL))
        await asyncio.sleep(0)
        rid, = chat.s.perms
        assert chat.s.status == "waiting" and not t.done()
        if how == "stop":
            chat.s.clear_perms()
        else:
            chat.s.answer(rid, how != "deny", always=how == "always")
        return await t
    r = asyncio.run(go())["result"]
    assert bool(r.get("isError")) == (how in ("deny", "stop")) and ("word0" in str(r)) == (how in ("allow", "always"))
    assert chat.row["reach"] == ("auto" if how == "always" else "ask") and not chat.s.perms and not chat.s.consents


def test_auto_does_not_ask(chat):
    chat.db["reach"], chat.row["reach"] = "ask", "auto"
    assert "word0" in str(asyncio.run(window.later(chat.s, CALL))) and not chat.sent


def test_over_the_api(api, tmp_path):
    assert api("PATCH", "/api/settings", {"reach": "always"}).status == 400
    old = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json
    assert old["reach"] == "off"
    try:
        assert api("PATCH", "/api/settings", {"reach": "ask"}).json["reach"] == "ask"
        new = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json
        assert new["reach"] == "ask"
        assert api("PATCH", f"/api/sessions/{old['id']}", {"reach": "auto"}).json["reach"] == "auto"
        assert api("PATCH", f"/api/sessions/{old['id']}", {"reach": "x"}).status == 400
        assert api("POST", "/api/sessions", {"cwd": str(tmp_path), "reach": "auto"}).json["reach"] == "auto"
    finally:
        api("PATCH", "/api/settings", {"reach": "off"})
