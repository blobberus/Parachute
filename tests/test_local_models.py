"""No weights or inference engine needed. Header fixtures and the test listener live only for each test."""
import asyncio
import os
import struct
from types import SimpleNamespace

import pytest
from aiohttp import web

from server import local_models as local


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "MODELS", tmp_path / "models")
    monkeypatch.setattr(local, "SERVER", tmp_path / "llama-server.exe")
    monkeypatch.setattr(local, "_budget", lambda: 10 * local.GIB)
    local.SERVER.touch()
    assert local.catalog() == []
    path = local.MODELS / "nested" / "tiny.gguf"
    path.parent.mkdir()
    path.write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 1, 1)
                     + struct.pack("<Q3sIIQ", 3, b"arr", 9, 8, 1) + struct.pack("<Q1s", 1, b"x")
                     + struct.pack("<Q1sIQQIQ", 1, b"w", 2, 90000, 100000, 0, 0) + b"x")
    return path


def test_catalog_is_lazy_and_private(model):
    row, = local.catalog()
    assert row == dict(id=row["id"], name="tiny", parameters="9B", loaded=False, reason="")
    assert row["id"].startswith("local:") and "nested" not in row["id"]
    assert local.reason("../../tiny.gguf")
    local.SERVER.unlink()
    assert "Install" in local.reason(row["id"])
    model.write_bytes(b"GGUF")
    assert "Invalid" in local.reason(row["id"])


def test_memory_rechecked_at_launch(model, monkeypatch):
    row, = local.catalog()
    monkeypatch.setattr(local, "_Worker", lambda *_: pytest.fail("started a worker"))
    monkeypatch.setattr(local, "_budget", lambda: local.GIB)
    assert "Not enough RAM" in local.reason(row["id"])
    with pytest.raises(RuntimeError, match="Not enough RAM"):
        asyncio.run(anext(local.generate(row["id"], [])))


def test_stream_and_reuse(model, monkeypatch):
    async def check():
        row, = local.catalog()
        calls, workers = [], []

        async def health(req):
            assert req.headers["Authorization"] == "Bearer test"
            return web.json_response({"status": "ok"})

        async def respond(req):
            data = await req.json()
            assert data["stream_options"]["include_usage"]
            calls.append(data["messages"])
            if len(data["messages"]) > 1:
                return web.Response(status=400, text="exceeds context size")
            return web.Response(text='data: {"choices":[{"delta":{"content":"Hi"}}]}\n\n'
                                     'data: {"choices":[],"usage":{"completion_tokens":12}}\n\ndata: [DONE]\n\n')

        app = web.Application()
        app.add_routes([web.get("/health", health), web.post("/v1/chat/completions", respond)])
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", 0).start()

        class Worker:
            token = "test"
            job = True
            ready = False
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"

            def __init__(self, key):
                workers.append(self)
                self.key = key

            def alive(self):
                return True

            def resident(self):
                return 1

        monkeypatch.setattr(local, "_Worker", Worker)
        monkeypatch.setattr(local, "_worker", None)
        try:
            messages = [dict(role=r, content=str(i)) for i, r in enumerate(("user", "assistant", "user"))]
            for _ in range(2):
                events = [event async for event in local.generate(row["id"], messages)]
                assert events[-3:] == [{"progress": 1}, {"text": "Hi"}, {"tokens": 12}]
                assert local.catalog()[0]["loaded"]
            assert calls == [messages, messages[-1:]] * 2
            assert len(workers) == 1
        finally:
            await runner.cleanup()

    asyncio.run(check())



def test_folder_opens_in_the_default_file_manager(monkeypatch, tmp_path):
    from server import app as web_app
    opened = []
    monkeypatch.setattr(local, "MODELS", tmp_path / "models")
    monkeypatch.setattr(os, "startfile", opened.append)
    req = SimpleNamespace(match_info={"action": "folder"})
    monkeypatch.setattr(web_app, "local_desktop", lambda r: False)
    with pytest.raises(PermissionError):
        asyncio.run(web_app.manage_local(req))
    assert opened == []
    monkeypatch.setattr(web_app, "local_desktop", lambda r: True)
    asyncio.run(web_app.manage_local(req))
    assert opened == [tmp_path / "models"] and opened[0].is_dir()
