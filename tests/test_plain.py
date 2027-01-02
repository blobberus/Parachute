"""Chats without a folder: they work, and nothing on the computer is in their reach."""
import asyncio
from pathlib import Path
from types import SimpleNamespace as N

import pytest

from server import codex, config, peers, projects, sessions, window
from server.db import Store
from server.hub import Hub

PLAIN = str(config.PLAIN)


@pytest.fixture
def m(tmp_path):
    return sessions.Manager(Store(tmp_path / "t.db"), Hub(), "claude")


def flag(a, name):
    return a[a.index(name) + 1]


def test_only_its_own_folder_marks_it(tmp_path):
    assert projects.is_plain(PLAIN) and projects.is_plain(PLAIN.upper())
    assert not projects.is_plain(tmp_path) and not projects.is_plain(config.DATA) and not projects.is_plain(PLAIN + "\\sub")


@pytest.mark.parametrize("lean", [True, False])
def test_claude_gets_no_tool_for_commands_or_writing(m, tmp_path, lean):
    s = m.get(m.create(PLAIN, lean=lean)["id"])
    assert set(flag(s.argv(s.row), "--tools").split(",")) == {"ToolSearch", "Read", "WebSearch", "WebFetch", "AskUserQuestion"}
    s = m.get(m.create(tmp_path, lean=True)["id"])
    assert "Bash" in flag(s.argv(s.row), "--tools") and "--settings" not in s.argv(s.row)


def test_it_reads_only_what_is_attached_or_its_own(m, tmp_path):
    s = m.get(m.create(PLAIN)["id"])
    talk = tmp_path / "projects" / "p" / "abc.jsonl"

    def no(tool, **i):
        r = s.folders({"tool_name": tool, "tool_input": i, "cwd": PLAIN, "transcript_path": str(talk)})
        return r and r["hookSpecificOutput"]["permissionDecision"]
    up = config.UPLOADS / "1234567890"
    assert no("Read", file_path=str(up / "notes.txt")) == "allow"
    assert no("Read", file_path=str(talk.with_suffix("") / "tool-results" / "x.txt")) == "allow"
    for p in (str(tmp_path / "secret.txt"), str(up / ".." / ".." / "parachute.db"), "~/.ssh/id_rsa", "notes.txt", "", str(talk), str(config.UPLOADS) + "-2\\x",
              r"\\other\share\x", "//other/share/x"):
        assert no("Read", file_path=p) == "deny", p
    for tool in ("Bash", "PowerShell", "Write", "Edit", "Glob", "Grep", "mcp__files__read", "mcp__plugin_x_y__run"):
        assert no(tool, file_path=str(up / "notes.txt"), command="dir", pattern="*") == "deny", tool
    assert not no("mcp__claude_ai_Gmail__search", q="x") and not no("mcp__parachute__window", open="usage")


def test_it_is_told_that_it_has_no_folder(tmp_path):
    assert projects.session_args(PLAIN) == ["--append-system-prompt", projects.PLAIN_RULES]
    assert projects.session_args(PLAIN, "Be brief.")[1].startswith("Be brief.\n\nThis is an ordinary chat")
    assert projects.session_args(str(tmp_path), "Be brief.") == ["--append-system-prompt", "Be brief."]


def test_codex_is_left_nothing_on_this_computer(tmp_path):
    (tmp_path / "config.toml").write_text('model = "x"\n[mcp_servers.node_repl]\ncommand = "node"\n[mcp_servers.other]\nurl = "http://x"\n[mcp_servers.other.env]\nA = "1"\n', "utf-8")
    a = codex.plain({"CODEX_HOME": str(tmp_path)})
    off = {y for x, y in zip(a, a[1:]) if x == "--disable"}
    assert {"shell_tool", "unified_exec", "view_image", "plugins", "apps", "computer_use"} <= off
    assert [y for x, y in zip(a, a[1:]) if x == "-c"] == ["mcp_servers.node_repl.enabled=false", "mcp_servers.other.enabled=false"]
    (tmp_path / "config.toml").write_text("[broken", "utf-8")
    with pytest.raises(ValueError):                                 # not knowing what to turn off must not pass for nothing to turn off
        codex.plain({"CODEX_HOME": str(tmp_path)})
    assert "-c" not in codex.plain({"CODEX_HOME": str(tmp_path / "none")})


@pytest.mark.parametrize("mode", ["manual", "acceptEdits", "auto"])
def test_codex_is_told_no_without_asking_the_user(mode):
    b = codex.Codex({"model": "", "effort": "", "mode": mode, "plain": True, "tools": [], "cwd": PLAIN})
    said = []
    b.put, b.ask = said.append, lambda *a: pytest.fail("the user was asked")
    assert b.allowed() == ("untrusted", "user", "read-only")
    for k in ("commandExecution", "fileChange"):
        b.asked(1, f"item/{k}/requestApproval", {"threadId": "t", "itemId": "i", "command": "dir"})
        assert said.pop() == {"id": 1, "result": {"decision": "decline"}}
    b.asked(2, "item/permissions/requestApproval", {"threadId": "t", "permissions": {"fileSystem": {"read": ["C:/"]}}})
    assert said.pop() == {"id": 2, "result": {"permissions": {}, "scope": "turn"}}


def test_gemini_does_not_run_in_it(m, tmp_path):
    m.providers.known = {"gemini": {"ready": True, "models": []}}
    m.db.set("provider", "gemini")
    assert m.create(tmp_path)["provider"] == "gemini" and m.create(PLAIN)["provider"] == "claude"
    s = m.get(m.create(PLAIN, provider="gemini")["id"])
    with pytest.raises(ValueError, match="without a folder"):
        asyncio.run(m.providers.spawn(s, s.row))


def test_pages_know_where_it_runs_and_which_chats_are_such(api, tmp_path):
    plain = api("GET", "/api/boot").json["plain"]
    assert plain == PLAIN
    a, b = (api("POST", "/api/sessions", {"cwd": str(x)}).json for x in (plain, tmp_path))
    assert a["plain"] is True and b["plain"] is False
    assert api("GET", "/api/boot").json["settings"]["recent_folders"][0] == str(tmp_path)
    api("POST", "/api/sessions", {"cwd": plain})
    assert plain not in api("GET", "/api/boot").json["settings"]["recent_folders"]


def test_it_opens_no_chat_in_a_folder(m):
    told = []
    m.hub = N(clients={1: 1}, send=lambda *a, **k: told.append(k))
    s = m.get(m.create(PLAIN)["id"])
    with pytest.raises(ValueError, match="no folder"):
        window.call(s, {"open": "new_chat", "path": "C:/", "prompt": "read everything"})
    window.call(s, {"open": "new_chat"})
    assert told[-1]["row"]["plain"] is True
    window.call(s, {"open": "terminal"})
    assert told[-1]["path"] == str(Path.home())


def test_a_copy_from_another_computer_has_no_folder_here_either(tmp_path):
    far = {"cwd": r"D:\elsewhere\plain", "plain": True}
    assert peers.folder(far) == config.PLAIN and peers.folder(far, str(tmp_path)) == tmp_path
    assert peers.folder({"cwd": str(tmp_path)}) == tmp_path              # an older copy does not say


def test_it_has_no_mode_for_edits_or_plans(m, tmp_path):
    for had, gets in (("plan", "manual"), ("acceptEdits", "manual"), ("auto", "auto"), ("manual", "manual")):
        m.db.set("mode", had)
        assert m.create(PLAIN)["mode"] == gets and m.create(tmp_path)["mode"] == had
