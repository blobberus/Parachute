"""Chats without a folder: they work, and nothing on the computer is in their reach."""
import pytest

from server import config, projects, sessions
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
    assert not no("Read", file_path=str(up / "notes.txt"))
    assert not no("Read", file_path=str(talk.with_suffix("") / "tool-results" / "x.txt"))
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
