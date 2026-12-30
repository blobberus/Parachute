"""Start Menu shortcut. Run by install.ps1:  python -m server.shortcut

It carries the same application id as the window, so Windows shows one taskbar button with
Parachute's icon, and pinning it works. Without the id a pinned button would be plain Python.
"""
import os
import sys
from pathlib import Path

import pythoncom
from win32com.propsys import propsys, pscon
from win32com.shell import shell, shellcon

from .config import ROOT, WEB

APP_ID = "Parachute.App"
ICON = WEB / "app.ico"


def make():
    menu = os.environ.get("PARACHUTE_START") or shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, None, 0)
    lnk = Path(menu) / "Parachute.lnk"
    s = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    s.SetPath(str(Path(sys.executable).with_name("pythonw.exe")))
    s.SetArguments(f'"{ROOT / "desktop.py"}"')
    s.SetWorkingDirectory(str(ROOT))
    s.SetIconLocation(str(ICON), 0)
    s.SetDescription("A desktop home for Claude Code")
    p = s.QueryInterface(propsys.IID_IPropertyStore)
    p.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
    p.Commit()
    s.QueryInterface(pythoncom.IID_IPersistFile).Save(str(lnk), True)
    shell.SHChangeNotify(shellcon.SHCNE_ASSOCCHANGED, shellcon.SHCNF_IDLIST, None, None)     # redraw icons
    return lnk


if __name__ == "__main__":
    make()
