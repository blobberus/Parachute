"""Fan-out of live events to every connected window and phone."""
import asyncio
import json


class Hub:
    def __init__(self):
        self.clients = {}

    def add(self, ws):
        q = asyncio.Queue(maxsize=2000)
        self.clients[ws] = q
        return q

    def drop(self, ws):
        self.clients.pop(ws, None)

    def send(self, **msg):
        data = json.dumps(msg, ensure_ascii=False)
        for ws, q in list(self.clients.items()):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:          # a stalled client reloads its state on reconnect
                self.drop(ws)
                asyncio.ensure_future(ws.close())
