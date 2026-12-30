"""Redraws the icons in web/. Needs requirements-dev.txt and Edge:  python tools/icons.py

Each size is drawn on its own pixel grid. Small sizes drop the ribs and use fewer, thicker lines,
because a shrunken large icon turns to mush on the taskbar.
"""
import io
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parent.parent / "web"
BG, FG = "#101413", "#8ad3bb"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def svg(size, tile=True, square=False):
    small, mid = size <= 24, size <= 48
    r = 0 if square else 13
    back = f'<rect width="64" height="64" rx="{r}" fill="{BG}"/>' if tile else ""
    line = 5 if small else 3.2 if mid else 1.7
    canopy = ("M5 32C5 16 17 6 32 6s27 10 27 26z" if small else
              "M6 31C6 15 17.500 6 32 6s26 9 26 25c-3.200-4.500-10-4.500-13 0-3.200-4.500-10-4.500-13 0-3.200-4.500-10-4.500-13 0C16 26.500 9.200 26.500 6 31z")
    ribs = "" if small else f'<path d="M19 30C19.500 18 25 9 32 7.500 39 9 44.500 18 45 30" fill="none" stroke="{BG}" stroke-width="{3 if mid else 2}"/>'
    lines = "M8 32 30 52M56 32 34 52" + ("" if small else "M19.500 31 31 50M44.500 31 33 50")
    load = '<rect x="26" y="48" width="12" height="11" rx="2" fill="%s"/>' % FG if mid else '<rect x="27.500" y="49" width="9" height="9" rx="2" fill="%s"/>' % FG
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{back}<path d="{canopy}" fill="{FG}"/>{ribs}'
            f'<path d="{lines}" stroke="{FG}" stroke-width="{line}" stroke-linecap="round" fill="none"/>{load}</svg>')


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge")
        page = b.new_page()

        def png(size, square=False):
            page.set_viewport_size({"width": size, "height": size})
            page.set_content(f'<style>*{{margin:0}}svg{{display:block;width:{size}px;height:{size}px}}</style>{svg(size, square=square)}')
            return page.screenshot(omit_background=True)
        shots = [(s, png(s)) for s in SIZES]
        (WEB / "icon-180.png").write_bytes(png(180, square=True))        # iOS rounds the corners itself
        (WEB / "icon-512.png").write_bytes(png(512, square=True))
        b.close()
    (WEB / "icon.svg").write_text(svg(512), "utf-8")
    out, at = io.BytesIO(struct.pack("<3H", 0, 1, len(shots))), 6 + 16 * len(shots)
    out.seek(0, 2)
    for s, d in shots:
        out.write(struct.pack("<4B2H2I", s % 256, s % 256, 0, 0, 1, 32, len(d), at))
        at += len(d)
    out.write(b"".join(d for _, d in shots))
    (WEB / "parachute.ico").write_bytes(out.getvalue())


if __name__ == "__main__":
    main()
