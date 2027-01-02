"""One text-only chat on the shared local runtime. Selecting a model starts no process."""
import asyncio
from contextlib import aclosing

from .bridge import Bridge


class LocalChat(Bridge):
    name = "Local chat"
    task = None

    def __init__(self, session, row):
        super().__init__(row)
        self.session = session

    async def open(self):
        return {}

    def take(self, message):
        if message is None:
            self.kill()
        else:
            super().take(message)

    def kill(self):
        if self.returncode is None:
            for job in self.jobs:
                job.cancel()
            self.returncode = 0
            self.stdout.q.put_nowait(None)
            self.stderr.q.put_nowait(None)
            self.ended.set()

    async def interrupt(self):
        if self.task:
            self.task.cancel()

    def messages(self, text):
        # Only this session's visible dialogue. Never replay tools, thinking, or a refused prompt.
        s = self.session
        events = s.m.db.events(s.id, before=s.sent["seq"], limit=200)
        gone = {e["of"] for e in events if e["t"] == "unsent"}
        messages = []
        for e in events:
            if e["t"] not in ("user", "text") or e["seq"] in gone or not e["text"]:
                continue
            role = "user" if e["t"] == "user" else "assistant"
            if not messages and role == "assistant":
                continue
            if messages and messages[-1]["role"] == role:
                messages[-1]["content"] += "\n\n" + e["text"]
            else:
                messages.append({"role": role, "content": e["text"]})
        if messages and messages[-1]["role"] == "user":
            messages.pop()  # previous turn was interrupted before a reply
        return [*messages, {"role": "user", "content": text}]

    async def prompt(self, text, pics):
        from . import local_models

        self.begin()
        self.task = asyncio.current_task()
        pieces, thoughts, cut = [], [], ""
        try:
            async with aclosing(local_models.generate(self.model, self.messages(text))) as stream:
                async for event in stream:
                    if "progress" in event:
                        self.session.m.hub.send(ch="local_progress", sid=self.session.id, model=self.model, progress=event["progress"])
                    if delta := event.get("think"):
                        if not thoughts:
                            self.start_live("thinking")
                        self.live(delta, "thinking")
                        thoughts.append(delta)
                    cut = event.get("cut", cut)
                    if delta := event.get("text"):
                        if not pieces:
                            self.text("".join(thoughts), kind="thinking")
                            thoughts = []
                            self.start_live("text")
                        self.live(delta)
                        pieces.append(delta)
                    if "tokens" in event:
                        self.spent(self.model, 0, 0, 0, event["tokens"])
        except asyncio.CancelledError:
            pass
        finally:
            self.task = None
            self.text("".join(thoughts), kind="thinking")      # stopped, or cut off, before it answered
            self.text("".join(pieces))
            if cut:
                self.out({"type": "system", "subtype": "notice", "text": cut})
        self.finish()
