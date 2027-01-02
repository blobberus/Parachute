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
