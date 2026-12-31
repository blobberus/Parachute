"""Web pages inside the Parachute window, for reading a link beside a chat.

Each page is a WebView2 control laid over its tab. It shares the browser process the window already runs, so a
page costs one renderer, and it is put to sleep while its tab is hidden. It has its own profile: sites never see
Parachute's cookie, and nothing in a page can call the window.
"""
import json
import re

from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Memory
from Microsoft.Web.WebView2.WinForms import WebView2
from System import Action
from System.Drawing import Color, Rectangle
from System.Windows.Forms import Keys

WEB = re.compile(r"https?://[^\s]+", re.I)
# With Ctrl, while a page has the keyboard. The names are those of web/js/keys.js.
KEYS = {Keys.L: "address", Keys.W: "w", Keys.T: "t", Keys.N: "n", Keys.Tab: "tab", Keys.O: "o", Keys.B: "b", Keys.K: "p", Keys.H: "h", Keys.D: "d", Keys.S: "s", Keys.M: "m", Keys.Oemcomma: ",",
        Keys.Oemtilde: "`", Keys.PageDown: "pagedown", Keys.PageUp: "pageup", **{getattr(Keys, f"D{n}"): str(n) for n in range(1, 10)}}
SHIFTED = {Keys.T: "shift+t", Keys.W: "shift+w", Keys.N: "shift+n", Keys.Tab: "shift+tab"}


class Panes:
    """Called from the page through the window's bridge. Every call is moved to the window's own thread."""

    def __init__(self, win):
        self.win, self.views = win, {}

    def ui(self, fn):
        form = self.win.native
        if form and not form.IsDisposed:
            form.BeginInvoke(Action(fn))

    def tell(self, pid, **what):
        """Runs on the window's thread, so it must not wait for the page."""
        self.win.native.webview.CoreWebView2.ExecuteScriptAsync(
            f"dispatchEvent(new CustomEvent('webpane',{{detail:{json.dumps({'id': pid, **what})}}}))")

    def open(self, pid, url):
        if not WEB.fullmatch(url):
            raise ValueError("Only web addresses open here.")
        self.ui(lambda: self._open(pid, url))

    def _open(self, pid, url):
        if pid in self.views:
            self.views[pid].CoreWebView2 and self.views[pid].CoreWebView2.Navigate(url)
            return
        form = self.win.native
        v = self.views[pid] = WebView2()
        v.Visible = False
        v.DefaultBackgroundColor = Color.White
        form.Controls.Add(v)
        v.BringToFront()

        def ready(_, args):
            if not args.IsSuccess:
                self.tell(pid, error="The page view could not start.")
                return
            if self.views.get(pid) is not v:                       # closed while starting
                return
            c = v.CoreWebView2
            c.Settings.IsStatusBarEnabled = False
            state = lambda *_: self.tell(pid, url=str(c.Source), title=str(c.DocumentTitle), back=c.CanGoBack, forward=c.CanGoForward)
            c.SourceChanged += state
            c.DocumentTitleChanged += state
            c.HistoryChanged += state
            c.NavigationStarting += lambda _, a: self.tell(pid, busy=True)
            c.NavigationCompleted += lambda _, a: self.tell(pid, busy=False)
            c.NewWindowRequested += lambda _, a: self._popup(pid, a)
            c.ProcessFailed += lambda _, a: self.tell(pid, error="This page stopped working. Reload it.")
            c.Navigate(url)
        v.CoreWebView2InitializationCompleted += ready
        v.GotFocus += lambda *_: self.tell(pid, focus=True)
        v.KeyDown += lambda _, a: self._key(pid, a)
        env = form.webview.CoreWebView2.Environment
        o = env.CreateCoreWebView2ControllerOptions()
        o.ProfileName = "web"
        v.EnsureCoreWebView2Async(env, o)

    def _popup(self, pid, a):
        """A link that wants a new window becomes a tab. Windows a page opens by itself are dropped."""
        a.Handled = True
        if a.IsUserInitiated and WEB.fullmatch(str(a.Uri)):
            self.tell(pid, popup=str(a.Uri))

    def _key(self, pid, a):
        key = a.Control and not a.Alt and (SHIFTED if a.Shift else KEYS).get(a.KeyCode)
        if key:
            a.Handled = True
            self.win.native.webview.Focus()                        # what opens next needs the keyboard
            self.tell(pid, key=key)

    def place(self, pid, x, y, w, h, shown, rest=False):
        """Physical pixels from the window's top left. `rest`: its tab is hidden, so let it sleep."""
        def go():
            v = self.views.get(pid)
            if not v:
                return
            if shown:
                v.Bounds = Rectangle(int(x), int(y), max(1, int(w)), max(1, int(h)))
            if bool(shown) != v.Visible:
                v.Visible = bool(shown)
            c = v.CoreWebView2
            if c:
                c.MemoryUsageTargetLevel = Memory.Low if rest else Memory.Normal
                if rest and not c.IsDocumentPlayingAudio:
                    c.TrySuspendAsync()                            # wakes by itself when shown again
        self.ui(go)

    def go(self, pid, what):
        def act():
            v = self.views.get(pid)
            c = v and v.CoreWebView2
            if c:
                {"back": c.GoBack, "forward": c.GoForward, "reload": c.Reload, "stop": c.Stop, "focus": v.Focus}[what]()
        self.ui(act)

    def close(self, pid=None):
        """One page, or all of them when the app itself reloads."""
        def act():
            for k in [pid] if pid else list(self.views):
                if v := self.views.pop(k, None):
                    self.win.native.Controls.Remove(v)
                    v.Dispose()
        self.ui(act)
