"""PowerPoint files: exact rendering through PowerPoint, text editing through python-pptx.

PowerPoint runs in a separate short-lived process (this module as a script), so a hang or a
crash there cannot take the server down. Without PowerPoint the viewer falls back to outlines.
"""
import asyncio
import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

from .config import CACHE, NO_WINDOW

WIDTH = 1600
_lock = asyncio.Lock()          # PowerPoint is one shared instance: one export at a time


def outline(path):
    """Each slide's text shapes, positioned as percentages of the slide."""
    from pptx import Presentation
    prs = Presentation(path)
    W, H = prs.slide_width, prs.slide_height
    out = []

    def shapes(items, prefix=""):
        for s in items:
            if s.shape_type == 6:                                   # group: child coordinates differ
                yield from ((x, False) for x, _ in shapes(s.shapes))
            elif s.has_text_frame:
                yield s, True

    for n, slide in enumerate(prs.slides):
        boxes = []
        for s, placed in shapes(slide.shapes):
            box = {"id": s.shape_id, "name": s.name, "text": "\n".join(p.text for p in s.text_frame.paragraphs)}
            if placed and s.width:
                box.update(x=100 * s.left / W, y=100 * s.top / H, w=100 * s.width / W, h=100 * s.height / H)
            boxes.append(box)
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide and \
            slide.notes_slide.notes_text_frame else ""
        out.append({"n": n, "shapes": boxes, "notes": notes})
    return {"ratio": W / H, "slides": out}


def _set_text(tf, text):
    """Replace text paragraph by paragraph, keeping each paragraph's first run formatting."""
    import copy
    lines = text.split("\n")
    while len(tf.paragraphs) < len(lines):
        last = tf.paragraphs[-1]._p
        last.addnext(copy.deepcopy(last))
    for p in tf.paragraphs[len(lines):]:
        p._p.getparent().remove(p._p)
    for p, line in zip(tf.paragraphs, lines):
        if p.text == line:
            continue
        runs = p.runs
        if runs:
            runs[0].text = line
            for r in runs[1:]:
                r._r.getparent().remove(r._r)
            for br in p._p.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}br"):
                p._p.remove(br)
        elif line:
            p.add_run().text = line


def edit(path, slide, shape_id, text):
    from pptx import Presentation
    p = Path(path)
    prs = Presentation(p)

    def find(items):
        for s in items:
            if s.shape_type == 6:
                if hit := find(s.shapes):
                    return hit
            elif s.shape_id == shape_id and s.has_text_frame:
                return s
    s = find(prs.slides[slide].shapes)
    if s is None:
        raise ValueError("That text box is no longer on this slide.")
    _set_text(s.text_frame, text)
    tmp = p.with_name(f".{p.name}.tmp")
    prs.save(tmp)
    try:
        tmp.replace(p)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise PermissionError("Close this file in PowerPoint first, then try again.")


async def render(path):
    """Export slides to PNG, cached by content. Returns the folder of slide images."""
    p = Path(path)
    key = hashlib.sha256(p.read_bytes()).hexdigest()[:24]
    out = CACHE / "slides" / key
    if (out / "done").exists():
        return out
    async with _lock:
        if (out / "done").exists():
            return out
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            work = Path(tmp) / ("deck" + p.suffix)          # a copy: never locks the original
            shutil.copyfile(p, work)
            pngs = Path(tmp) / "png"
            pngs.mkdir()
            proc = await asyncio.create_subprocess_exec(
                sys.executable.replace("pythonw", "python"), "-m", "server.slides", str(work), str(pngs),
                cwd=Path(__file__).parent.parent, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, creationflags=NO_WINDOW)
            try:
                _, err = await asyncio.wait_for(proc.communicate(), 120)
            except asyncio.TimeoutError:
                proc.kill()
                raise RuntimeError("PowerPoint took too long to render this file.")
            if proc.returncode:
                last = err.decode("utf-8", "replace").strip().splitlines()[-1:]
                raise RuntimeError("PowerPoint could not render this file. " + "".join(last)[:200])
            shutil.rmtree(out, ignore_errors=True)
            shutil.copytree(pngs, out)
            (out / "done").touch()
    old = sorted((CACHE / "slides").iterdir(), key=lambda d: d.stat().st_mtime)[:-40]
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return out


def _export(src, out):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    app = win32com.client.DispatchEx("PowerPoint.Application")
    had = app.Presentations.Count               # the user may have decks open in the same instance
    prev = app.AutomationSecurity
    app.AutomationSecurity = 3                  # macros off
    try:
        prs = app.Presentations.Open(src, ReadOnly=True, Untitled=False, WithWindow=False)
        try:
            h = round(WIDTH * prs.PageSetup.SlideHeight / prs.PageSetup.SlideWidth)
            for i in range(1, prs.Slides.Count + 1):
                prs.Slides(i).Export(str(Path(out) / f"{i - 1}.png"), "PNG", WIDTH, h)
        finally:
            prs.Close()
    finally:
        app.AutomationSecurity = prev
        if not had and not app.Presentations.Count and not app.Visible:
            app.Quit()


if __name__ == "__main__":
    _export(sys.argv[1], sys.argv[2])
