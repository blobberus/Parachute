"""Fan-out of live events to every connected window and phone, each getting only what it shows."""
import asyncio
import json
import time

NEWS = {"row", "gone", "session", "status", "perm", "perm_done"}      # what a computer that looks on is woken for


class Client:
    def __init__(self, account="", device=""):
        self.q = asyncio.Queue(maxsize=2000)
        self.account, self.device = account, device        # account: the only one it sees, "" for all
        self.focus = False                                  # the user is looking at this window
        self.watch = set()                                  # chats on its screen: only these stream word by word


class Hub:
    def __init__(self):
        self.clients = {}
        self.owner = lambda sid: ""                         # chat id -> its account, set by the Manager
        self.start = self.ver = int(time.time() * 1000)     # never repeats a number of an earlier run
        self.touched, self.bells = {}, {}                   # account -> {chat id: version}, account -> Event

    def add(self, ws, account="", device=""):
        c = self.clients[ws] = Client(account, device)
        return c

    def drop(self, ws):
        self.clients.pop(ws, None)

    def looking(self, sid):
        """Whether the user is looking at this chat on any device."""
        return any(c.focus and sid in c.watch for c in self.clients.values())

    def kick(self, device):
        """Closes a device's connection. It comes back only if it is still paired."""
        for ws, c in list(self.clients.items()):
            if c.device == device:
                self.drop(ws)
                asyncio.ensure_future(ws.close())

    def put(self, ws, c, data):
        try:
            c.q.put_nowait(data)
        except asyncio.QueueFull:          # a stalled client reloads its state on reconnect
            self.drop(ws)
            asyncio.ensure_future(ws.close())

    def send(self, to=None, **msg):
        """`to` limits it to devices of that account, "" meaning the windows on this computer."""
        ch, sid = msg["ch"], msg.get("sid") or (msg.get("row") or {}).get("id")
        who = self.owner(sid) if sid else ""
        if ch in NEWS and sid and to != "":
            self.ring(sid, [to or who] if to or who else list(self.bells))
        data = None
        for ws, c in list(self.clients.items()):
            if c.account != to if to is not None else c.account and who and c.account != who:
                continue
            if ch == "live" and sid not in c.watch:
                continue
            data = data or json.dumps(msg, ensure_ascii=False)
            self.put(ws, c, data)

    # ---- other computers looking on (server/peers.py) ----
    def ring(self, sid, accounts):
        self.ver += 1
        for a in accounts:
            self.touched.setdefault(a, {})[sid] = self.ver
            if b := self.bells.pop(a, None):
                b.set()

    def news(self, account, ver):
        """Chats of an account that changed after `ver`, or None when that is unknown and all must be read."""
        if not self.start <= ver <= self.ver:
            return None
        return [s for s, v in self.touched.get(account, {}).items() if v > ver]

    async def wait(self, account, ver, timeout):
        if self.news(account, ver) == []:
            try:
                await asyncio.wait_for(self.bells.setdefault(account, asyncio.Event()).wait(), timeout)
            except asyncio.TimeoutError:
                pass
