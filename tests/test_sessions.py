from server.config import LEAN_TOOLS


def test_lean_loads_connector_tools_on_demand():
    # Without ToolSearch every connector's tools are loaded in full: +25k tokens per chat, measured.
    assert "ToolSearch" in LEAN_TOOLS.split(",")


def test_session_lifecycle(api, tmp_path):
    s = api("POST", "/api/sessions", {"cwd": str(tmp_path), "model": "haiku"}).json
    assert s["model"] == "haiku" and s["status"] == "idle"
    assert s["id"] in [x["id"] for x in api("GET", "/api/boot").json["sessions"]]
    assert api("PATCH", f"/api/sessions/{s['id']}", {"title": "Renamed"}).status == 200
    assert api("DELETE", f"/api/sessions/{s['id']}").status == 200
    assert s["id"] not in [x["id"] for x in api("GET", "/api/boot").json["sessions"]]


def test_no_mode_skips_permissions(api, tmp_path):
    assert "bypassPermissions" not in api("GET", "/api/boot").json["modes"]
    s = api("POST", "/api/sessions", {"cwd": str(tmp_path)}).json
    api("PATCH", f"/api/sessions/{s['id']}", {"mode": "bypassPermissions"})
    assert next(x for x in api("GET", "/api/boot").json["sessions"] if x["id"] == s["id"])["mode"] != "bypassPermissions"


def test_main_account_cannot_be_removed(api):
    assert api("DELETE", "/api/accounts/main").status == 400


def test_history_only_opens_claude_transcripts(api, tmp_path):
    f = tmp_path / "x.jsonl"
    f.write_text("{}")
    assert api("POST", "/api/history/open", {"path": str(f), "cwd": str(tmp_path), "account": "main", "title": "x"}).status == 400


def test_usage_adds_up():
    from server.db import Store
    from pathlib import Path
    from conftest import DATA
    db = Store(Path(DATA) / "usage-test.db")
    u = {"m": {"inputTokens": 1, "outputTokens": 5, "cacheReadInputTokens": 2, "cacheCreationInputTokens": 3, "costUSD": .5}}
    db.add_turn("s", "main", "chat", u)
    db.add_turn("s", "main", "ask", u)
    assert db.totals("s")["output"] == 10 and db.totals("s")["cost"] == 1
