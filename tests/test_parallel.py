import json
import sqlite3
from pathlib import Path

from conftest import DATA

from server.sessions import seed, snapshot


def new(api, tmp_path, **k):
    return api("POST", "/api/sessions", {"cwd": str(tmp_path), "model": "haiku", **k}).json


def row(sid):
    c = sqlite3.connect(Path(DATA) / "parachute.db")
    c.row_factory = sqlite3.Row
    return dict(c.execute("select * from sessions where id=?", (sid,)).fetchone())


def test_from_a_highlight_without_history(api, tmp_path):
    a = new(api, tmp_path)
    b = api("POST", f"/api/sessions/{a['id']}/parallel", {"keep": False, "passage": "PERIOD = 12", "source": "tides.py, lines 3",
                                                          "thread": [{"q": "What is it?", "a": "A tidal period."}]}).json
    assert b["id"] != a["id"] and b["model"] == "haiku" and "seed" not in b
    ev = api("GET", f"/api/sessions/{b['id']}/events").json["events"]
    assert [e["t"] for e in ev] == ["notice", "user", "text"]
    s = row(b["id"])
    assert "PERIOD = 12" in s["seed"] and "A tidal period." in s["seed"] and not s["fork_from"]
    assert not api("GET", f"/api/sessions/{a['id']}/events").json["events"]


def test_whole_chat_copies_the_record_and_leaves_the_original(api, tmp_path):
    a = new(api, tmp_path)
    c = sqlite3.connect(Path(DATA) / "parachute.db")
    c.execute("insert into events values(?,?,?,?)", (a["id"], 1, 1.0, json.dumps({"t": "user", "text": "hello"})))
    c.commit()
    b = api("POST", f"/api/sessions/{a['id']}/parallel", {}).json
    assert [e["t"] for e in api("GET", f"/api/sessions/{b['id']}/events").json["events"]] == ["user", "notice"]
    assert len(api("GET", f"/api/sessions/{a['id']}/events").json["events"]) == 1


def test_highlight_with_no_chat_open(api, tmp_path):
    b = api("POST", "/api/sessions/new/parallel", {"cwd": str(tmp_path), "passage": "x", "source": "a.py"})
    assert b.status == 200 and b.json["model"] == "claude-opus-5-5"
    assert api("POST", "/api/sessions/new/parallel", {"passage": "x"}).status == 400
    assert api("POST", "/api/sessions/nope/parallel", {}).status == 404


def test_snapshot_drops_a_half_written_line(tmp_path):
    f = tmp_path / "t.jsonl"
    f.write_bytes(b'{"a":1}\n{"b":')
    assert Path(snapshot(f, "00000000-0000-0000-0000-000000000000")).read_bytes() == b'{"a":1}\n'


def test_seed_is_empty_without_a_passage():
    assert seed("", "x", []) == ""


def test_usage_for_all_time(api):
    c = sqlite3.connect(Path(DATA) / "parachute.db")
    c.execute("insert into turns values('old',?,'main','chat','m',1,7,0,0,0.5)", (1000000000,))
    c.commit()
    out = lambda d: sum(x["output"] for x in api("GET", f"/api/usage?days={d}").json["days"])
    assert out(0) - out(90) == 7
