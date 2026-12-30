"""Requests for permission: each one stays until it is answered, or until whoever asked is gone."""
import types

import pytest

from server.sessions import Session


@pytest.fixture
def s():
    sent, told = [], []
    db = types.SimpleNamespace(one=lambda *a: {"account": "main", "started": 1}, add_event=lambda *a: 1, add_turn=lambda *a: None,
                               update=lambda *a, **k: None)
    m = types.SimpleNamespace(db=db, hub=types.SimpleNamespace(send=lambda **k: sent.append(k)), push_session=lambda *a: None, queue={}, tell=lambda *a: told.append(a))
    x = Session(m, {"id": "s"})
    x.sent, x.told, x.wrote = sent, told, []
    x.write = x.wrote.append
    x.turn, x.status = True, "working"
    return x


def ask(s, rid, agent=None):
    s.handle({"type": "control_request", "request_id": rid, "request": {
        "subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": "a"}, **({"agent_id": agent} if agent else {})}})


def start(s, tid):
    s.handle({"type": "system", "subtype": "task_started", "task_type": "local_agent", "task_id": tid, "tool_use_id": "u" + tid,
              "description": "Look around", "is_backgrounded": True})


END = {"type": "result", "modelUsage": {}}


def test_an_agents_request_outlives_the_turn(s):
    start(s, "a1")
    ask(s, "r1", "a1")
    s.handle(END)
    assert list(s.perms) == ["r1"] and s.status == "waiting"
    assert s.perms["r1"]["agent_name"] == "Look around"
    s.answer("r1", True)
    assert s.wrote[-1]["response"]["response"]["behavior"] == "allow"
    assert s.status == "idle"                       # the chat's own turn is over


def test_a_request_after_the_turn(s):
    start(s, "a1")
    s.handle(END)
    assert s.status == "idle"
    ask(s, "r1", "a1")
    assert s.status == "waiting"


def test_the_chats_own_request_ends_with_the_turn(s):
    ask(s, "r1")
    s.handle(END)
    assert not s.perms and s.status == "idle"


def test_requests_go_with_their_agent(s):
    start(s, "a1")
    start(s, "a2")
    ask(s, "r1", "a1")
    ask(s, "r2", "a2")
    s.handle({"type": "system", "subtype": "task_notification", "task_id": "a1", "status": "stopped"})
    assert list(s.perms) == ["r2"] and s.status == "waiting"
    s.handle({"type": "control_cancel_request", "request_id": "r2"})
    assert not s.perms and s.status == "working"
