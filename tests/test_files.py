import asyncio
from pathlib import Path

import pytest
from pptx import Presentation

from server import files, gitops, office, projects, skills, slides


def test_edit_refuses_to_overwrite_newer_file(api, tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"one\r\n")
    r = api("GET", f"/api/file?path={f.as_posix()}").json
    assert api("PUT", "/api/file", {"path": str(f), "text": "two\r\n", "version": r["version"]}).status == 200
    assert f.read_bytes() == b"two\r\n"
    assert api("PUT", "/api/file", {"path": str(f), "text": "three", "version": r["version"]}).status == 409
    assert f.read_bytes() == b"two\r\n"


def test_find_and_grep(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "tides.py").write_text("PERIOD = 12\n")
    assert "tides.py" in str(files.find(tmp_path, "tide"))
    assert "PERIOD" in str(files.grep(tmp_path, "PERIOD"))


def test_slide_text_keeps_formatting(tmp_path):
    f = tmp_path / "d.pptx"
    d = Presentation()
    s = d.slides.add_slide(d.slide_layouts[0])
    s.shapes.title.text = "Old"
    s.shapes.title.text_frame.paragraphs[0].runs[0].font.bold = True
    d.save(f)
    slides.edit(f, 0, s.shapes.title.shape_id, "New title")
    run = Presentation(f).slides[0].shapes.title.text_frame.paragraphs[0].runs[0]
    assert run.text == "New title" and run.font.bold


def test_workbook(tmp_path):
    from openpyxl import Workbook
    w = Workbook()
    w.active.append(["port", 4])
    w.save(tmp_path / "a.xlsx")
    assert "port" in str(office.workbook(tmp_path / "a.xlsx"))


def test_git_status_stage_commit(repo):
    (repo / "a.txt").write_text("two\n")
    go = lambda c: asyncio.run(c)
    assert len(go(gitops.status(repo))["files"]) == 1
    assert "+two" in str(go(gitops.diff(repo, "a.txt")))
    go(gitops.act(repo, "stage", ["a.txt"]))
    go(gitops.act(repo, "commit", message="second"))
    st = go(gitops.status(repo))
    assert not st["files"] and st["log"][0]["subject"] == "second"


def test_project_round_trip():
    p = projects.create("Tide notes")["path"]
    projects.update(p, {"instructions": "Be brief."})
    projects.add_file(p, "../../f.txt", "aGk=")
    v = projects.view(p)
    assert v["instructions"] == "Be brief." and [f["name"] for f in v["files"]] == ["f.txt"]
    assert "knowledge/f.txt" in " ".join(projects.session_args(p))
    with pytest.raises(ValueError):
        projects.create("con")


@pytest.mark.parametrize("src, out", [
    ("a/b", ("a/b", "")), ("a/b@c", ("a/b", "c")), ("https://github.com/a/b.git", ("a/b", "")),
    ("https://github.com/a/b/tree/main/skills/x", ("a/b", "skills/x"))])
def test_skill_sources(src, out):
    assert skills.parse(src) == out


def test_skill_front_matter():
    assert skills.front("---\nname: x\ndescription: >\n  one\n  two\n---\nbody") == {"name": "x", "description": "one two"}


def test_names_finds_folders_and_files_by_name(tmp_path):
    (tmp_path / "alpha" / "deep" / "Reports").mkdir(parents=True)
    (tmp_path / "alpha" / "deep" / "report.txt").write_text("x")
    (tmp_path / "node_modules" / "reports").mkdir(parents=True)
    got = files.names(str(tmp_path), "report")
    assert got["done"] and {x["path"] for x in got["items"]} == {"alpha/deep/Reports", "alpha/deep/report.txt"}
    assert got["items"][0]["dir"]
    assert [x["path"] for x in files.names(str(tmp_path), "report", dirs=True)["items"]] == ["alpha/deep/Reports"]
    assert files.names(str(tmp_path), "")["items"] == []


def test_upload_keeps_the_name_but_not_the_folder(api):
    from urllib.parse import quote
    r = api("POST", "/api/upload?name=" + quote("..\\..\\evil:name.txt"), "big file")
    assert r.status == 200, r.text
    p = Path(r.json["path"])
    assert p.name == "evil_name.txt" and p.parent.parent.name == "uploads"
    assert p.read_text() == '"big file"' and r.json["size"] == 10


def test_dictation_drops_filler_sounds_only():
    from server.voice import unfill
    assert unfill("Okay so um I want you to look, uh, at chat.js.") == "Okay so I want you to look at chat.js."
    assert unfill("Um, open the file.") == "Open the file."
    assert unfill("The drum umbrella hummed.") == "The drum umbrella hummed."
    assert unfill("Uh-huh I'm fine") == "Uh-huh I'm fine"
