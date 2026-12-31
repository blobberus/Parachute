"""Real terminals (ConPTY) that survive a page reload or a phone going to sleep."""
import asyncio
import os
import shutil
import threading
import time
import uuid

from winpty import PtyProcess

from .config import child_env

KEEP = 200_000          # characters of scrollback replayed to a window that reconnects


class Term:
    def __init__(self, argv, cwd, env, title, loop, on_exit):
        self.id = uuid.uuid4().hex[:12]
        self.title, self.cwd, self.loop = title, cwd, loop
        self.buf, self.clients, self.alive = "", set(), True
        self.on_exit, self.created = on_exit, time.time()
        self.pty = PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(30, 100))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                s = self.pty.read(65536)
                if s:
                    self.loop.call_soon_threadsafe(self._push, s)
        except (EOFError, OSError, ConnectionError):
            pass
        try:
            self.loop.call_soon_threadsafe(self._end)
        except RuntimeError:            # the server is already closing
            pass

    def _push(self, s):
        self.buf = (self.buf + s)[-KEEP:]
        for q in self.clients:
            q.put_nowait(s)

    def _end(self):
        self.alive = False
        self._push("\r\n\x1b[2m[process ended]\x1b[0m\r\n")
        for q in self.clients:
            q.put_nowait(None)
        self.on_exit(self)

    def write(self, s):
        if self.alive:
            self.pty.write(s)

    def resize(self, cols, rows):
        if self.alive and 2 <= cols <= 1000 and 2 <= rows <= 1000:
            self.pty.setwinsize(rows, cols)

    def close(self):
        if self.alive:
            self.pty.terminate(force=True)


class Terminals:
    def __init__(self, hub, claude):
        self.items, self.hub, self.claude = {}, hub, claude

    def view(self):
        return [{"id": t.id, "title": t.title, "cwd": t.cwd} for t in self.items.values()]

    def open(self, kind, cwd, account_dir="", resume="", run=None):
        """`run` is (command, title, environment) of something other than Claude Code or a shell."""
        env = child_env(account_dir)
        if run:
            argv, title, env = run[0], run[1], {**env, **run[2]}
        elif kind == "claude":
            argv, title = [self.claude, *(["--resume", resume] if resume else [])], "Claude Code"
        elif kind == "login":
            argv, title = [self.claude, "auth", "login"], "Sign in"
        else:
            sh = shutil.which("pwsh") or shutil.which("powershell") or os.environ.get("COMSPEC", "cmd.exe")
            argv, title = [sh, *(["-NoLogo"] if "cmd" not in os.path.basename(sh).lower() else [])], "Terminal"
        t = Term(argv, cwd, env, title, asyncio.get_running_loop(), self._ended)
        self.items[t.id] = t
        self.hub.send(ch="terms", terms=self.view())
        return t

    def _ended(self, t):
        self.items.pop(t.id, None)
        self.hub.send(ch="terms", terms=self.view())

    def close(self):
        for t in list(self.items.values()):
            t.close()
