"""Fan-out of live events to every connected window and phone, each getting only what it shows."""
import asyncio
import json
import time

NEWS = {"row", "gone", "session", "status", "perm", "perm_done"}      # what a computer that looks on is woken for


class Client:
    def __init__(self, device=""):
        self.q = asyncio.Queue(maxsize=2000)
        self.device = device
        self.focus = False                                  # the user is looking at this window
        self.watch = set()                                  # chats on its screen: only these stream word by word


class Hub:
    def __init__(self):
        self.clients = {}
        self.start = self.ver = int(time.time() * 1000)     # never repeats a number of an earlier run
        self.touched, self.bell = {}, None                  # chat id -> version, and the Event that computers looking on wait for

    def add(self, ws, device=""):
        c = self.clients[ws] = Client(device)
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

    def send(self, **msg):
        ch, sid = msg["ch"], msg.get("sid") or (msg.get("row") or {}).get("id")
        if ch in NEWS and sid:
            self.ring(sid)
        data = None
        for ws, c in list(self.clients.items()):
            if ch == "live" and sid not in c.watch:
                continue
            data = data or json.dumps(msg, ensure_ascii=False)
            self.put(ws, c, data)

    # ---- other computers looking on (server/peers.py) ----
    def ring(self, sid):
        self.ver += 1
        self.touched[sid] = self.ver
        if self.bell:
            self.bell.set()
            self.bell = None

    def news(self, ver):
        """Chats that changed after `ver`, or None when that is unknown and all must be read."""
        if not self.start <= ver <= self.ver:
            return None
        return [s for s, v in self.touched.items() if v > ver]

    async def wait(self, ver, timeout):
        if self.news(ver) == []:
            self.bell = self.bell or asyncio.Event()
            try:
                await asyncio.wait_for(self.bell.wait(), timeout)
            except asyncio.TimeoutError:
                pass
