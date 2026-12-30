"""Makes Parachute.zip, an empty copy for other people:  python tools/package.py [folder]

It holds only committed files, so chats, accounts, settings and keys cannot get in: they live in DATA.
The result is also checked against the private patterns the commit hook uses.
"""
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = (".githooks/", ".gitattributes", ".gitignore")
SECRETS = [r"sk-ant-[\w-]{10,}", r"gh[pousr]_\w{20,}", r"github_pat_\w{20,}", r"-----BEGIN [A-Z ]*PRIVATE KEY"]


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True).stdout


def desktop():
    from win32com.shell import shell, shellcon
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))


def main(out):
    if git("status", "--porcelain").strip():
        raise SystemExit("Commit first: the ZIP is made from the last commit.")
    private = Path(os.environ.get("LOCALAPPDATA", "")) / "Parachute" / "private-patterns.txt"
    mine = private.read_text("utf-8").splitlines() if private.exists() else []
    bad = re.compile("|".join(f"(?:{p})" for p in [*SECRETS, *(x.strip() for x in mine if x.strip())]), re.I)
    files = {}
    for name in git("ls-files", "-z").decode().split("\0"):
        if not name or name.startswith(SKIP):
            continue
        data = git("show", f"HEAD:{name}")
        if name == "CLAUDE.md":                                  # the owner's own commit goal is not for others
            data = re.sub(rb" The owner's goal is [^\n]*", b"", data)
        if name.endswith((".cmd", ".ps1")):
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        if m := bad.search(data.decode("utf-8", "ignore")) or bad.search(name):
            raise SystemExit(f"Stopped: {name} holds something private ({m.group()[:4]}...).")
        files[name] = data
    path = Path(out) / "Parachute.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo("Parachute/" + name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    print(f"{path}: {len(files)} files, {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else desktop())
