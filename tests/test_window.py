from types import SimpleNamespace as N

import pytest

from server import window
from server.config import DEFAULTS


class Db(dict):
    def set(self, k, v):
        self[k] = v

    def update(self, sid, **k):
        self.updated = sid, k

    def add_event(self, sid, e):
        self.told = e["text"]

    def settings(self):
        return dict(self)


@pytest.fixture
def chat(tmp_path):
    sent = []
    m = N(db=Db(DEFAULTS), hub=N(clients={1: 1}, send=lambda **k: sent.append(k)), tell_settings=lambda: sent.append({"ch": "settings"}), view=lambda i: {"id": i}, push_session=lambda i: None,
          parallel=lambda i: {"id": "p"}, create=lambda *a, **k: {"id": "n"})
    row = {"cwd": str(tmp_path), "account": "main", "model": "m", "effort": "", "mode": "manual", "lean": 1}
    return N(m=m, id="s", row=row, opened=0, auto=False, sent=sent)


def test_opens(chat, tmp_path):
    (tmp_path / "a.py").write_text("x")
    window.call(chat, {"open": "file", "path": "a.py", "line": 3, "place": "below"})
    assert chat.sent[-1] == {"ch": "ui", "sid": "s", "open": "file", "where": "down", "path": str(tmp_path / "a.py"), "line": 3}
    window.call(chat, {"open": "git"})
    assert chat.sent[-1]["path"] == str(tmp_path)
    for bad in ({"open": "file", "path": "nope.py"}, {"open": "permissions"}, {"open": "look", "theme": "../x"}, {"open": "look"}):
        with pytest.raises(ValueError):
            window.call(chat, bad)


def test_new_chats_are_capped_and_a_closed_window_is_reported(chat):
    for _ in range(window.MAX_CHATS):
        window.call(chat, {"open": "parallel_chat"})
    with pytest.raises(ValueError):
        window.call(chat, {"open": "new_chat"})
    assert chat.m.db.updated == ("p", {"seed": window.BRANCHED}) and "told" in chat.m.db.told
    chat.m.hub.clients = {}
    r = window.reply(chat, {"id": 1, "method": "tools/call", "params": {"name": "window", "arguments": {"open": "usage"}}})
    assert r["result"]["isError"] and "No Parachute window" in r["result"]["content"][0]["text"]


def test_a_chat_claude_started_cannot_start_another(chat):
    chat.auto = True
    with pytest.raises(ValueError):
        window.call(chat, {"open": "new_chat", "prompt": "again"})
    window.call(chat, {"open": "git"})


def test_look_changes_only_the_look(chat):
    window.call(chat, {"open": "look", "theme": "tokyo-night", "pattern": "dots", "accent": "#a97bff"})
    assert chat.m.db["pattern"]["kind"] == "dots" and chat.m.db["pattern"]["size"] == 10
    assert {k for k in DEFAULTS if chat.m.db[k] != DEFAULTS[k]} == {"theme", "pattern", "accent"}
