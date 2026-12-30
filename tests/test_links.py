"""Links to files in chats: Claude writes them in many ways, and each has to open the right file."""
from urllib.parse import quote

import pytest

from server import files


@pytest.fixture
def work(tmp_path):
    top = tmp_path / "My work"
    for f in ("src/app.py", "src/deep/only.py", "a/same.txt", "b/same.txt", "clip2.mp4", "notes 1.md", "50%25.txt", "C#4.txt"):
        (top / f).parent.mkdir(parents=True, exist_ok=True)
        (top / f).write_text("x")
    return top


@pytest.mark.parametrize("target, name, line", [
    ("src/app.py", "src/app.py", 0), ("./src/app.py", "src/app.py", 0), (r"src\app.py", "src/app.py", 0),
    ("src/app.py:42", "src/app.py", 42), ("src/app.py:42:7", "src/app.py", 42), ("src/app.py:42-50", "src/app.py", 42),
    ("src/app.py#L42", "src/app.py", 42), ("src/app.py#L42-L50", "src/app.py", 42), ("notes 1.md#a-heading", "notes 1.md", 0),
    ("notes%201.md", "notes 1.md", 0), ("clip2.mp4", "clip2.mp4", 0), ("50%25.txt", "50%25.txt", 0), ("C#4.txt", "C#4.txt", 0),
    ("/src/app.py", "src/app.py", 0), ("My work/src/app.py:3", "src/app.py", 3), ("only.py:9", "src/deep/only.py", 9),
    ("deep/only.py", "src/deep/only.py", 0), ("src/", "src", 0)])
def test_relative(work, target, name, line):
    r = files.locate(target, str(work))
    assert (r["path"], r["line"]) == (str((work / name).resolve()), line)


def test_absolute(work):
    f = (work / "src" / "app.py").resolve()
    p = f.as_posix()
    for t in (str(f), p, "/" + p, "file:///" + quote(p, safe="/:"), "file://localhost/" + p, "file:" + p, f"/{p[0].lower()}{p[2:]}"):
        assert files.locate(t + ":7", "C:\\") == {"path": str(f), "dir": False, "line": 7}, t


def test_home_and_variables(work, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(work))
    monkeypatch.setenv("WORKDIR", str(work))
    for t in ("~/src/app.py", r"%WORKDIR%\src\app.py"):
        assert files.locate(t, "C:\\")["path"].endswith("app.py")


def test_several_or_none(work):
    assert {c["name"] for c in files.locate("same.txt:3", str(work))["choices"]} == {"a/same.txt", "b/same.txt"}
    assert files.locate("a/same.txt", str(work))["path"].endswith("same.txt")
    with pytest.raises(FileNotFoundError, match="gone.py"):
        files.locate("gone.py:3", str(work))


@pytest.mark.parametrize("t", [r"\\server\share\a.txt", "//server/share/a.txt", "%5C%5Cserver%5Cshare%5Ca.txt"])
def test_never_reaches_another_computer(work, t):
    with pytest.raises(ValueError):
        files.locate(t, str(work))
