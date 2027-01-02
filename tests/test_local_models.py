"""No weights or inference engine needed. Header fixtures and the test listener live only for each test."""
import asyncio
import os
import struct
from types import SimpleNamespace

import pytest
from aiohttp import web

from server import local_models as local
from server import local_tuning as tuning


@pytest.fixture
def model(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "MODELS", tmp_path / "models")
    monkeypatch.setattr(local, "SERVER", tmp_path / "llama-server.exe")
    monkeypatch.setattr(local, "VULKAN", tmp_path / "ggml-vulkan.dll")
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
    assert row == dict(id=row["id"], name="tiny", parameters="9B", changed=0, loaded=False, reason="")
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

            def __init__(self, key, setup):
                workers.append(self)
                self.key, self.setup = key, setup

            def alive(self):
                return True

            def resident(self):
                return 1

            def progress(self):
                return 0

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


def gguf(path, meta, tensors):
    """A model file with nothing in it but a header: meta is {name: int, float or text}, tensors {name: bytes}."""
    text = lambda t: struct.pack("<Q", len(t)) + t.encode()
    out, at = struct.pack("<4sIQQ", b"GGUF", 3, len(tensors), len(meta)), 0
    for k, v in meta.items():
        out += text(k) + (struct.pack("<I", 8) + text(v) if isinstance(v, str) else struct.pack("<If", 6, v) if isinstance(v, float) else struct.pack("<II", 4, v))
    for name, size in tensors.items():
        out += text(name) + struct.pack("<IQIQ", 1, size, 0, at)
        at += size
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out + bytes(at))
    return path


META = {"general.architecture": "toy", "toy.block_count": 4, "toy.context_length": 32768, "toy.embedding_length": 64, "toy.attention.head_count": 4,
        "toy.attention.head_count_kv": 2, "general.sampling.temp": .6, "tokenizer.chat_template": "{{ enable_thinking }} {{ reasoning_effort }}", "toy.nextn_predict_layers": 1}
GIB = local.GIB


@pytest.fixture
def toy(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "MODELS", tmp_path / "models")
    monkeypatch.setattr(local, "SERVER", tmp_path / "llama-server.exe")
    monkeypatch.setattr(local, "VULKAN", tmp_path / "ggml-vulkan.dll")
    monkeypatch.setattr(local, "_budget", lambda: 10 * GIB)
    monkeypatch.setattr(local, "_worker", None)
    monkeypatch.setattr(local, "saved", {})
    local.SERVER.touch()
    gguf(local.MODELS / "toy.gguf", META, {"token_embd.weight": 100, **{f"blk.{i}.ffn.weight": 1000 for i in range(4)}, "output.weight": 300})
    return local.catalog()[0]["id"]


def test_header_tells_what_can_be_tuned(toy):
    info = next(local._files())[1].info
    assert (info.layers, info.context, info.experts, info.thinks) == (4, 32768, 0, True)
    assert info.blocks == [1000] * 4 and info.output == 300
    assert info.kv == 4 * 2 * (16 + 16) * 2             # layers, heads, a key and a value of 64/4 numbers, 2 bytes each


def test_every_setting_is_explained_and_has_a_valid_default(toy):
    for gpu in (True, False):
        info = SimpleNamespace(**{**vars(next(local._files())[1].info), "experts": 8})
        items = [i for g in tuning.sheet(info, 8, gpu) for i in g["items"]]
        assert len({i["key"] for i in items}) == len(items)
        for i in items:
            assert i["label"] and i["short"].endswith(".") and i["help"]
            assert i["default"] is None and i["auto"] or tuning.valid(i, i["default"]), i["key"]
            assert "none" not in i or tuning.valid(i, i["none"])


def test_changes_are_checked_kept_and_undone(toy):
    d = local.tune(toy)
    item = {i["key"]: i for g in d["groups"] for i in g["items"]}
    assert item["temperature"]["default"] == .6 and item["temperature"]["advised"] and "advised" not in item["top_k"]
    assert item["context"]["max"] == 32768 and "cpu_experts" not in item and item["gpu_layers"]["off"]
    assert local.tune(toy, {"context": 8192, "stop": ["User:"], "top_p": 1})["values"] == {"context": 8192, "stop": ["User:"], "top_p": 1}
    assert local.catalog()[0]["changed"] == 3
    for bad in ({"context": 99999}, {"context": True}, {"context": 2048.5}, {"context": "4096"}, {"temperature": float("nan")}, {"template": "--port"},
                {"nope": 1}, {"stop": [""]}, {"offload_kv": 1}, {"instructions": ["x"]}, {"cpu_experts": 1}):
        with pytest.raises(ValueError):
            local.tune(toy, bad)
    assert local.tune(toy, {"context": None, "top_p": .95, "stop": []})["values"] == {} == local.saved[toy]
    with pytest.raises(ValueError):
        local.tune("local:gone", {"context": 8192})


def test_command_line_and_request(toy):
    setup = lambda: next(local._files())[1]
    s = setup()
    args = tuning.arguments(s.values, s.plan, None)
    pairs = dict(zip(args[::2], args[1::2]))
    assert pairs["--ctx-size"] == "4096" and pairs["--n-gpu-layers"] == "0" and pairs["--load-mode"] == "none" and "--chat-template" not in pairs
    assert s.plan["ram"] == s.plan["total"] == s.info.size + 3 * GIB           # as before there were settings
    assert tuning.request(s.values, s.mine) == {"max_tokens": 1024}             # the maker's advice is left to the engine
    before = s.loads
    local.tune(toy, {"temperature": .2, "max_tokens": -1, "thinking": "off"})
    s = setup()
    assert s.loads == before                                                    # so the loaded model answers the next message
    assert tuning.request(s.values, s.mine) == {"temperature": .2, "chat_template_kwargs": {"enable_thinking": False}, "thinking_budget_tokens": 0}
    local.tune(toy, {"cache_type": "q8_0", "flash": "off", "template": "chatml", "batch": 4096, "rope_scale": .5})
    s = setup()
    args = tuning.arguments(s.values, s.plan, None)
    pairs = dict(zip(args[::2], args[1::2]))
    assert s.loads != before and pairs["--flash-attn"] == "on" and pairs["--cache-type-v"] == "q8_0"
    assert pairs["--chat-template"] == "chatml" and pairs["--batch-size"] == "4096" and pairs["--rope-freq-scale"] == "0.5"


def test_effort_and_guessing_ahead(toy):
    setup = lambda: next(local._files())[1]
    plain = setup().plan["ram"]
    local.tune(toy, {"effort": "low", "ahead": 2})
    s = setup()
    args = tuning.arguments(s.values, s.plan, None)
    assert args[args.index("--spec-type"):][:4] == ["--spec-type", "draft-mtp", "--spec-draft-n-max", "2"] and s.plan["ram"] == plain + tuning.DRAFT
    assert tuning.request(s.values, s.mine)["chat_template_kwargs"] == {"reasoning_effort": "low"}
    local.tune(toy, {"thinking": "off"})                                        # nothing to put effort into
    s = setup()
    assert tuning.request(s.values, s.mine)["chat_template_kwargs"] == {"enable_thinking": False}
    s.info = SimpleNamespace(**{**vars(s.info), "effort": False, "ahead": 0})    # a model without them is not offered them
    assert not {"effort", "ahead"} & {i["key"] for g in tuning.sheet(s.info, 8, True) for i in g["items"]}


def test_named_setups(toy):
    local.tune(toy, {"temperature": 1, "effort": "high"})
    hard = local.tune(toy, {"setup": ["save", " Hard "]})
    assert hard["setups"] == {"Hard": {"temperature": 1, "effort": "high"}} and hard["values"] == hard["setups"]["Hard"]
    quick = local.tune(toy, {"temperature": .7, "effort": None, "thinking": "off"})
    assert list(quick["setups"]) == ["Hard"] and local.tune(toy, {"setup": ["save", "Quick"]})["values"] == {"temperature": .7, "thinking": "off"}
    assert local.tune(toy, {"setup": ["use", "Hard"]})["values"] == {"temperature": 1, "effort": "high"}        # nothing of the other stays behind
    assert local.catalog()[0]["changed"] == 2
    for bad in ("Hard", ["save", ""], ["use", "Gone"], ["erase", "Hard"], ["save", "x" * 41], ["use", ["Hard"]]):
        with pytest.raises(ValueError):
            local.tune(toy, {"setup": bad})
    local.tune(toy, {"setup": ["remove", "Hard"]})
    assert list(local.tune(toy, {"setup": ["remove", "Quick"]})["setups"]) == [] and local.saved[toy] == {"temperature": 1, "effort": "high"}


def test_plan_shares_a_model_between_card_and_memory():
    info = SimpleNamespace(size=10 * GIB, layers=10, experts=0, blocks=[GIB] * 10, moe=[0] * 10, output=0, kv=1 << 15, context=131072, thinks=False, effort=False, ahead=0, meta={})
    plan = lambda free, **v: tuning.plan(info, {**tuning.settle(tuning.sheet(info, 8, True), v)}, free)
    assert plan(None)["layers"] == 0 and plan(0)["layers"] == 0 and plan(0)["gpu"] == 0
    assert plan(20 * GIB)["layers"] == 10
    some = plan(6 * GIB)
    assert some["layers"] == 4 and some["gpu"] <= 6 * GIB - tuning.SPARE and some["ram"] < plan(None)["ram"]
    assert plan(6 * GIB, gpu_layers=9)["gpu"] > 6 * GIB                         # asked for by hand: refused later, not changed
    assert plan(6 * GIB, context=65536)["layers"] < 4 == plan(6 * GIB, context=65536, offload_kv=False)["layers"]
    info.experts, info.moe = 8, [GIB * 3 // 4] * 10
    mixed = plan(6 * GIB)
    assert mixed["layers"] == 10 and 0 < mixed["experts"] < 10                 # all layers, some experts held back
    assert plan(6 * GIB, cpu_experts=10)["gpu"] < mixed["gpu"]


def test_card_is_read_from_the_engine(toy, monkeypatch):
    monkeypatch.setattr(local, "_card", (0, None))
    asked = []
    out = b"Available devices:\n  Vulkan0: Small (4096 MiB, 1000 MiB free)\n  Vulkan1: Big (TM) (12226 MiB, 11454 MiB free)\n"
    monkeypatch.setattr(local.subprocess, "run", lambda *a, **k: asked.append(a) or SimpleNamespace(stdout=out, stderr=b""))
    assert local.card() is None and not asked                                   # without the library nothing is started
    local.VULKAN.touch()
    assert local.card() == local.card() == ("Vulkan1", "Big (TM)", 11454 << 20, 12226 << 20) and len(asked) == 1
    d = local.tune(toy, {"gpu_layers": 2})
    assert d["plan"]["layers"] == 2 and d["plan"]["card"] == "Big (TM)" and not d["reason"]
    monkeypatch.setattr(local, "_card", (local.time.monotonic(), ("Vulkan1", "Big", GIB // 2, GIB)))
    assert "graphics memory" in local.reason(toy)


def test_full_context():
    chat = list("ABCDEFG")                                                      # A question, B answer ... G the new question
    assert tuning.shorten(chat, "rolling") == list("CDEFG")
    assert tuning.shorten(chat, "middle") == list("ABEFG") and tuning.shorten(list("ABEFG"), "middle") == list("ABG")
    assert tuning.shorten(list("ABG"), "middle") == ["G"] and tuning.shorten(["G"], "rolling") is None
    assert tuning.shorten(chat, "stop") is None


def test_stream_thinking_instructions_and_cut(toy):
    local.tune(toy, {"instructions": "Be brief", "max_tokens": 64})
    sent = []

    class Answer:
        status = 200

        async def __aenter__(self):
            async def lines():
                for x in (b'{"choices":[{"delta":{"reasoning_content":"Hm"}}]}', b'{"choices":[{"delta":{"content":"Hi"},"finish_reason":null}]}',
                          b'{"choices":[{"delta":{},"finish_reason":"length"}]}', b'{"choices":[],"usage":{"completion_tokens":64}}', b"[DONE]"):
                    yield b"data: " + x + b"\n"
            self.content = lines()
            return self

        async def __aexit__(self, *a):
            pass

    client = SimpleNamespace(post=lambda url, json, **k: sent.append(json) or Answer())

    async def go():
        return [e async for e in local._stream(client, [{"role": "user", "content": "x"}], next(local._files())[1])]
    events = asyncio.run(go())
    assert events[:3] == [{"think": "Hm"}, {"text": "Hi"}, {"tokens": 64}] and "limit of 64" in events[3]["cut"]
    assert sent[0]["messages"][0] == {"role": "system", "content": "Be brief"} and sent[0]["max_tokens"] == 64
