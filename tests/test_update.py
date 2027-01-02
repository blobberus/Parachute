"""The update log is followed by agents on other computers, so what it points at has to exist."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / ".update").read_text("utf-8")
ENTRIES = re.split(r"^### (?=\d+\. )", TEXT.split("## Adding an entry")[0], flags=re.M)[1:]


def named(line):
    return re.findall(r"`([^`]+)`", line)


def test_numbers_run_down_to_one():
    assert [int(e.split(".")[0]) for e in ENTRIES] == list(range(len(ENTRIES), 0, -1))


def test_each_entry_since_135_is_the_next_version():
    for e in ENTRIES:
        n, v = int(e.split(".")[0]), re.match(r"\d+\. Alpha (0\.\d+): ", e)
        assert (v and v[1]) == (f"0.{n - 134}" if n > 134 else None), e.split("\n")[0]


@pytest.mark.parametrize("entry", ENTRIES, ids=lambda e: e.split(" (")[0])
def test_entry(entry):
    lines = {m[1]: m[2] for m in re.finditer(r"^- (Files|Check|Commits?): (.*)$", entry, re.M)}
    files = named(lines["Files"])
    assert files and all((ROOT / f).exists() for f in files), files
    for part in lines.get("Check", "").split(";"):
        if part:
            name, *places = named(part)
            assert places and all(name in (ROOT / p).read_text("utf-8") for p in places), part
    if (ROOT / ".git").exists():
        for c in named(lines.get("Commits") or lines["Commit"]):
            assert subprocess.run(["git", "merge-base", "--is-ancestor", c, "HEAD"], cwd=ROOT).returncode == 0, c
