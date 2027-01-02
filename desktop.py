"""The Parachute window. Starts the server if it is not running, opens the app, and stops it on close.

Run with the installed Python:  pythonw desktop.py     (install.ps1 makes a Start Menu shortcut)
"""
import ctypes
import json
import re
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

import webview
import win32api
import win32con
import win32event
import win32gui
import winerror

from server.config import DATA, LAUNCH_KEY, NO_WINDOW, PORT, ROOT, child_env
from server.shortcut import APP_ID, ICON

URL = f"http://127.0.0.1:{PORT}"
LOG = DATA / "server.log"
PLACE = DATA / "window.json"
FRAME = DATA / "frame.json"
TITLE = "Parachute"


def say(text, flags=win32con.MB_ICONERROR):
    return ctypes.windll.user32.MessageBoxW(0, text, TITLE, flags)


def alive():
    try:
        # Windows tries a closed port again and again until the time is up. An open one answers at once, however busy the server is.
        socket.create_connection(("127.0.0.1", PORT), .25).close()
        with urllib.request.urlopen(URL + "/api/health", timeout=1) as r:
            d = json.load(r)
            return d if d.get("parachute") is True else None
    except (OSError, ValueError):
        return None


def shell_call(**body):
    body["key"] = LAUNCH_KEY.read_text().strip()
    req = urllib.request.Request(URL + "/api/launch", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def start_server():
    if d := alive():
        if not d.get("stale", True) or d.get("busy"):
            return
        shell_call(stop=True)                                 # kept running for the phone, but from before an update
        end = time.time() + 20
        while alive() and time.time() < end:
            time.sleep(0.2)
    with open(LOG, "w", encoding="utf-8") as log:
        p = subprocess.Popen([sys.executable, "-m", "server.app"], cwd=ROOT, env=child_env(), stdout=log,
                             stderr=log, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    end = time.time() + 30
    while time.time() < end:
        if alive():
            return
        if p.poll() is not None:
            break
        time.sleep(0.02)
    raise RuntimeError(f"The Parachute server did not start.\n\n{LOG.read_text('utf-8', 'replace')[-900:]}")


def stop_server():
    """Unless it should keep running for the phone. The window is gone, so a failure is not worth a dialog."""
    for _ in range(3):
        try:
            if not shell_call()["keep"]:
                shell_call(stop=True)
            return
        except (OSError, ValueError):
            if not alive():
                return


class TitleBar:
    """Windows' own title bar in the theme's colours, so snapping and the window buttons work as usual.

    Colours need Windows 11; Windows 10 ignores them. The last ones are kept, so the window opens in them.
    """
    def __init__(self):
        self.hwnd, self.look = None, {"bar": "#17211e", "edge": "#2a3a35", "dark": True}
        try:
            self.set(**json.loads(FRAME.read_text()))
        except (OSError, ValueError, TypeError):
            pass

    def set(self, bar, edge, dark):
        if not all(re.fullmatch("#[0-9a-fA-F]{6}", str(c)) for c in (bar, edge)):
            raise ValueError("Not a colour.")
        self.look = {"bar": bar, "edge": edge, "dark": bool(dark)}
        self.paint()

    def attach(self, form):
        self.hwnd = form.Handle.ToInt32()
        form.update_title_bar_theme = self.paint              # else a change of Windows theme undoes ours
        # The sidebar already shows the icon and name. The taskbar keeps both.
        ctypes.windll.uxtheme.SetWindowThemeAttribute(self.hwnd, 1, (ctypes.c_uint32 * 2)(3, 3), 8)
        self.paint()

    def paint(self):
        if not self.hwnd:
            return
        bgr = [int(c[5:7] + c[3:5] + c[1:3], 16) for c in (self.look["bar"], self.look["edge"])]
        for attr, v in ((20, int(self.look["dark"])), (35, bgr[0]), (34, bgr[1])):      # buttons, bar, outline
            ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, attr, ctypes.byref(ctypes.c_int(v)), 4)

    def save(self):
        FRAME.write_text(json.dumps(self.look))


def in_view(hwnd, n=5):
    """In front, or with at least half of it not covered by other windows."""
    if not hwnd or win32gui.IsIconic(hwnd) or not win32gui.IsWindowVisible(hwnd):
        return False
    if win32gui.GetForegroundWindow() == hwnd:
        return True
    x, y, x2, y2 = win32gui.GetWindowRect(hwnd)
    at = [(x + (x2 - x) * (2 * i + 1) // (2 * n), y + (y2 - y) * (2 * j + 1) // (2 * n)) for i in range(n) for j in range(n)]
    return 2 * sum(win32gui.GetAncestor(win32gui.WindowFromPoint(p), win32con.GA_ROOT) == hwnd for p in at) >= len(at)


class Bridge:
    """The page tells the window when a file has unsaved changes."""
    def __init__(self):
        self._dirty = 0
        self._bar = TitleBar()

    def frame(self, bar, edge, dark):
        self._bar.set(bar, edge, dark)

    def dirty(self, n):
        self._dirty = int(n)

    def viewed(self):
        """Whether the window can be seen, in front or beside other programs, and for how many seconds nobody touched the PC.
        The page cannot tell: a web tab takes the focus from it, and another program beside it does too."""
        idle = (win32api.GetTickCount() - win32api.GetLastInputInfo()) % 2 ** 32 / 1000
        return {"on": in_view(self._bar.hwnd), "idle": idle}

    def attention(self):
        """Claude needs an answer: flash the taskbar button until the window is looked at."""
        hwnd = self._bar.hwnd
        if hwnd and not in_view(hwnd):
            win32gui.FlashWindowEx(hwnd, win32con.FLASHW_TRAY | win32con.FLASHW_TIMERNOFG, 0, 0)

    def front(self):
        """A notification was clicked: bring the window up."""
        hwnd = self._bar.hwnd
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE if win32gui.IsIconic(hwnd) else win32con.SW_SHOW)
            ctypes.windll.user32.SetForegroundWindow(hwnd)

    def saves(self):
        """Its being here tells the page that this window can download (ALLOW_DOWNLOADS below)."""
        return True

    # Web pages in a tab: see webpane.py. Names with an underscore stay out of the page's reach.
    def web_open(self, pid, url):
        self._panes.open(pid, url)

    def web_place(self, pid, *at):
        self._panes.place(pid, *at)

    def web_go(self, pid, what):
        self._panes.go(pid, what)

    def web_close(self, pid=None):
        self._panes.close(pid)


def place():
    """Last window position, if it is still on a screen."""
    try:
        p = json.loads(PLACE.read_text())
        if any(s.x <= p["x"] + 60 < s.x + s.width and s.y <= p["y"] + 20 < s.y + s.height for s in webview.screens):
            return p
    except (OSError, ValueError, KeyError):
        pass
    return {"width": 1440, "height": 900}


def open_window():
    """The other instance's window. Title alone is not enough: a folder tab can be called Parachute too."""
    found = []

    def look(hwnd, _):
        if win32gui.GetWindowText(hwnd) == TITLE and win32gui.GetClassName(hwnd).startswith("WindowsForms10."):
            found.append(hwnd)
    win32gui.EnumWindows(look, None)
    return found[0] if found else None


def open_link(_, sender, args):
    """Links go to the default browser. Anything else, such as about:blank, only makes Windows say no app can open it."""
    args.set_Handled(True)
    url = str(args.get_Uri())
    if url.lower().startswith(("http://", "https://", "mailto:")):
        webbrowser.open(url)


def allow_notes(win):
    """Lets the app itself show Windows notifications, and gives text its right-click menu (Paste, Copy), which pywebview
    turns off. Pages in web tabs have their own control and are not asked for."""
    from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind as Kind
    from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as State
    from System import Action

    def asked(_, a):
        # The microphone (dictation) and camera (photos) too: left to WebView2, a prompt once refused stays refused.
        if a.PermissionKind in (Kind.Notifications, Kind.Microphone, Kind.Camera) and str(a.Uri).startswith(URL + "/"):
            a.State = State.Allow

    def attach():
        view = win.native.webview.CoreWebView2
        view.PermissionRequested += asked
        view.Settings.AreDefaultContextMenusEnabled = True       # main.js keeps it to text
    win.native.BeginInvoke(Action(attach))                    # waiting for the window's thread here could deadlock


def main():
    mutex = win32event.CreateMutex(None, False, f"Parachute-{PORT}")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        if hwnd := open_window():                             # already open: bring it forward
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE if win32gui.IsIconic(hwnd) else win32con.SW_SHOW)
            ctypes.windll.user32.SetForegroundWindow(hwnd)    # Windows may refuse; then it only flashes
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    start_server()
    bridge, once = Bridge(), [1]
    win = webview.create_window(TITLE, f"{URL}/pair?code={shell_call(window=True)['code']}", js_api=bridge, text_select=True,
                                min_size=(420, 480), background_color=bridge._bar.look["bar"], **place())

    def closing():
        if bridge._dirty and say("A file has unsaved changes. Close anyway?",
                                 win32con.MB_YESNO | win32con.MB_ICONWARNING) != 6:
            return False
        bridge._bar.save()
        hwnd = win.native.Handle.ToInt32()                    # win.width here would deadlock
        if win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWNORMAL:
            x, y, x2, y2 = win32gui.GetWindowRect(hwnd)
            k = ctypes.windll.user32.GetDpiForWindow(hwnd) / 96
            PLACE.write_text(json.dumps({"x": round(x / k), "y": round(y / k), "width": round((x2 - x) / k),
                                         "height": round((y2 - y) / k)}))

    def rest(on):
        """A minimised window gives memory back. Its chats go on, and it can still be told about them."""
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        from System import Action

        def act():
            win.native.webview.CoreWebView2.MemoryUsageTargetLevel = Level.Low if on else Level.Normal
        win.native.BeginInvoke(Action(act))

    win.events.closing += closing
    win.events.minimized += lambda: rest(True)
    win.events.restored += lambda: rest(False)
    win.events.before_show += lambda: bridge._bar.attach(win.native)
    from webview.platforms.edgechromium import EdgeChrome      # loads .NET, so not before the window is needed
    EdgeChrome.on_new_window_request = open_link
    from webpane import Panes
    bridge._panes = Panes(win)

    def loading():
        if once:
            once.clear()
            allow_notes(win)
    win.events.before_load += loading
    webview.settings["ALLOW_DOWNLOADS"] = True               # asks where to save
    webview.start(private_mode=False, storage_path=str(DATA / "webview"), icon=str(ICON))
    stop_server()
    mutex.Close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                                    # pythonw has no console to show it in
        say(str(e))
        raise
