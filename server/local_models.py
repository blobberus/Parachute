"""One private llama.cpp worker shared by local chats. Browsing only reads GGUF headers, and asks the engine for the graphics card."""
import asyncio
import hashlib
import json
import math
import os
import re
import secrets
import socket
import stat
import struct
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import win32api
import win32event
import win32job
import win32process

from . import local_tuning as tuning
from .config import DATA, NO_WINDOW

MODELS = DATA / "models"
SERVER = DATA / "llama" / "llama-server.exe"
VULKAN = SERVER.with_name("ggml-vulkan.dll")           # the part of the engine that uses a graphics card, see local_setup.py
GIB = 1 << 30
SCALARS = "BbHhIif?", "Qqd"                           # GGUF kinds 0 to 7 and 10 to 12
saved = {}                                            # model id -> what was changed in its settings. Read from the database at the start
_lock = asyncio.Lock()
_changing = threading.Lock()
_worker = None
_card = (0, None)


@lru_cache(maxsize=256)
def _header(path, size, modified):
    """GGUF v2/v3: its size, layers and the maker's advice, without mapping any weights, even for tokenizer arrays."""
    with path.open("rb") as f:
        def read(fmt):
            return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))

        def skip(n):
            if f.tell() + n > min(size, 256 << 20):
                raise ValueError
            f.seek(n, 1)

        magic, version, tensors, fields = read("4sIQQ")
        if magic != b"GGUF" or version not in (2, 3) or not 0 < tensors <= 200000 or fields > 50000:
            raise ValueError
        sizes = (1, 1, 2, 2, 4, 4, 4, 1, 0, 0, 8, 8, 8)
        meta, thinks, effort = {}, False, False
        for _ in range(fields):
            length, = read("Q")
            if length > 65535:
                raise ValueError
            name = f.read(length)
            kind, = read("I")
            if name == b"split.count" and kind == 2:
                if read("H")[0] > 1:
                    raise ValueError  # sizing one shard would underestimate the allocation
                continue
            count = 1
            if kind == 9:
                kind, count = read("IQ")
            if kind >= len(sizes) or kind == 9:
                raise ValueError
            if kind == 8:
                if count > 2000000:
                    raise ValueError
                for _ in range(count):
                    length, = read("Q")
                    if name in (b"general.architecture", b"tokenizer.chat_template") and length <= 1 << 20:
                        text = f.read(length)
                        if name == b"general.architecture":
                            meta["arch"] = text.decode("utf-8", "replace")
                        else:
                            thinks, effort = b"think" in text, b"reasoning_effort" in text
                    else:
                        skip(length)
            elif count <= 1024:
                got = read((SCALARS[0] + "  " + SCALARS[1])[kind] * count)
                meta[name.decode("utf-8", "replace")] = got[0] if count == 1 else got
            else:
                skip(sizes[kind] * count)
        params, places = 0, []
        for _ in range(tensors):
            length, = read("Q")
            if length > 65535:
                raise ValueError
            name = f.read(length)
            dims, = read("I")
            if not 1 <= dims <= 4:
                raise ValueError
            params += math.prod(read("Q" * dims))
            skip(4)
            places.append((read("Q")[0], name))
        if not params or f.tell() >= size:
            raise ValueError
        label = f"{params / 1e9:.3g}B" if params >= 1e9 else f"{params / 1e6:.3g}M"
        return _shape(label, size, size - f.tell(), meta, thinks, effort, sorted(places))


def _shape(label, size, data, meta, thinks, effort, places):
    """What local_tuning needs to know of a model. A tensor ends where the next one begins."""
    def of(key, other=0):
        v = meta.get(f"{meta.get('arch')}.{key}", other)
        return v if isinstance(v, (int, float, tuple)) else other
    whole = lambda v: v if isinstance(v, int) and 0 < v < 1 << 31 else 0
    layers = min(whole(of("block_count")), 4096)
    blocks, moe, output, words = [0] * layers, [0] * layers, 0, 0
    for (at, name), (end, _) in zip(places, [*places[1:], (data, b"")]):
        took = max(0, end - at)
        if (m := re.match(rb"blk\.(\d+)\.", name)) and int(m[1]) < layers:
            blocks[int(m[1])] += took
            moe[int(m[1])] += took if b"_exps." in name else 0
        elif name.startswith(b"output"):
            output += took
        elif name == b"token_embd.weight":
            words = took
    # The notes on a chat: a key and a value for each layer that looks back, 2 bytes a number.
    heads, kvs, width = whole(of("attention.head_count")), of("attention.head_count_kv"), whole(of("embedding_length"))
    one = width // heads if heads else 0
    pair = (whole(of("attention.key_length")) or one) + (whole(of("attention.value_length")) or one)
    looks = sum(whole(k) for k in kvs) if isinstance(kvs, tuple) else (whole(kvs) or heads) * -(-layers // (whole(of("full_attention_interval")) or 1))
    return SimpleNamespace(label=label, size=size, layers=layers, experts=whole(of("expert_count")), context=whole(of("context_length")),
                           blocks=blocks, moe=moe, output=output or words, kv=2 * pair * looks, thinks=thinks, effort=effort,
                           ahead=whole(of("nextn_predict_layers")), meta=meta)


def _budget():
    mem = win32api.GlobalMemoryStatusEx()
    # Keep RAM for Windows, existing chats and other apps. Commit can be tighter than free RAM.
    return min(mem["AvailPhys"] - max(3 * GIB, mem["TotalPhys"] // 5), mem["AvailPageFile"] - 2 * GIB)


def card(age=60):
    """The graphics card the engine would use, (its name there, what it is called, bytes free, bytes in all), or None.
    Asking starts the engine for a fifth of a second and loads no model."""
    global _card
    if not VULKAN.is_file() or not SERVER.is_file():
        return None
    if not _card[0] or time.monotonic() - _card[0] > age:
        try:
            out = subprocess.run([SERVER, "--list-devices"], capture_output=True, timeout=10, creationflags=NO_WINDOW, env=_env(), cwd=SERVER.parent)
            found = re.findall(r"^ *(\w+): (.+) \((\d+) MiB, (\d+) MiB free\)", (out.stdout + out.stderr).decode("utf-8", "replace"), re.M)
        except (OSError, subprocess.TimeoutExpired):
            found = []
        best = max(found, key=lambda d: int(d[3]), default=None)
        _card = time.monotonic(), best and (best[0], best[1], int(best[3]) << 20, int(best[2]) << 20)
    return _card[1]


def _env():
    return {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}


def _cpus():
    return max(1, win32process.GetProcessAffinityMask(win32api.GetCurrentProcess())[0].bit_count())


class _Setup:
    """A model with its settings, and what they come to on this computer now."""

    def __init__(self, ident, info, age=60):
        self.id, self.info, self.card = ident, info, card(age)
        self.groups = tuning.sheet(info, _cpus(), bool(self.card))
        self.saved = saved.get(ident) or {}
        self.mine = tuning.changed(self.groups, self.saved)
        self.values = tuning.settle(self.groups, self.saved)
        self.loads = tuning.loads(self.groups, self.values)
        worker = _worker if _worker and _worker.alive() else None
        self.ram, free = _budget(), self.card and self.card[2]
        if worker:                                    # it makes room for the next one
            self.ram += worker.resident()
            free = free and min(self.card[3], free + worker.setup.plan["gpu"])
        self.free = free
        self.plan = tuning.plan(info, self.values, free)

    def problem(self):
        p = self.plan
        if p["ram"] > self.ram:
            return f"Not enough RAM. Need {p['ram'] / GIB:.1f} GB, {max(0, self.ram) / GIB:.1f} GB safely available."
        if p["gpu"] > (self.free or 0):
            return f"Not enough graphics memory. Need {p['gpu'] / GIB:.1f} GB, {(self.free or 0) / GIB:.1f} GB free. Put fewer layers on the graphics card."
        if p["gpu"] and p["total"] > win32api.GlobalMemoryStatusEx()["AvailPageFile"] - 2 * GIB:
            return "Not enough virtual memory. Close some programs or put fewer layers on the graphics card."      # Windows counts graphics memory there too
        return ""


def _check(key, setup):
    if not SERVER.is_file():
        return "Install the local model engine in Settings."
    worker = _worker
    if worker and worker.alive() and _same(worker, key, setup):
        return "" if _budget() > 0 else "Not enough free RAM to continue safely."
    return setup.problem()


def _same(worker, key, setup):
    return worker.key == key and worker.setup.loads == setup.loads


def _files(only=None, age=60):
    MODELS.mkdir(parents=True, exist_ok=True)
    if MODELS.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return
    for root, dirs, files in os.walk(MODELS):
        # Never follow junctions or links into unrelated folders or network shares.
        folder = Path(root)
        dirs[:] = [d for d in dirs if not (folder / d).lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT]
        for name in sorted(files):
            if not name.lower().endswith(".gguf"):
                continue
            path = folder / name
            try:
                info = path.lstat()
                if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                ident = "local:" + hashlib.sha256(str(path.relative_to(MODELS)).lower().encode()).hexdigest()[:24]
                if only and ident != only:
                    continue
                key = (path, info.st_size, info.st_mtime_ns)
                setup = None
                try:
                    setup = _Setup(ident, _header(*key), age)
                    params, problem = setup.info.label, _check(key, setup)
                except (ValueError, struct.error, OverflowError):
                    params, problem = "", "Invalid or unsupported GGUF header."
                worker = _worker
                yield key, setup, dict(id=ident, name=path.stem, parameters=params, reason=problem, changed=len(setup.mine) if setup else 0,
                                       loaded=bool(worker and worker.key == key and worker.alive() and worker.ready))
            except OSError:
                continue


def catalog():
    return [row for _, _, row in _files()]


def _lookup(model_id, age=60):
    return next(((key, setup, row["reason"]) for key, setup, row in _files(model_id, age)),
                (None, None, "Model unavailable. Check the local models folder in Settings."))


def reason(model_id):
    return _lookup(model_id)[2]


def tune(model_id, wanted=None):
    """The settings of a model as Settings draws them, after the changes in `wanted`, or {"setup": [what to do, name]}."""
    key, setup, problem = _lookup(model_id, 2)
    if not setup:
        raise ValueError(problem)
    if wanted:
        with _changing:
            now = saved.get(model_id) or {}
            saved[model_id] = tuning.setups(setup.groups, now, wanted["setup"]) if "setup" in wanted else tuning.change(setup.groups, now, wanted)
        setup = _Setup(model_id, setup.info)
    worker, p = _worker, setup.plan
    return dict(id=model_id, name=key[0].stem, parameters=setup.info.label, groups=setup.groups, values=setup.mine,
                setups={n: tuning.changed(setup.groups, v) for n, v in setup.saved.get("setups", {}).items()},
                reason=_check(key, setup), reload=bool(worker and worker.alive() and worker.key == key and not _same(worker, key, setup)),
                plan=dict(p, of=setup.info.layers, moe=bool(setup.info.experts), ram_free=max(0, int(setup.ram)), gpu_free=setup.free or 0,
                          card=setup.card[1] if setup.card else ""))


class _Worker:
    ready = False

    def __init__(self, key, setup):
        self.key, self.setup, self.used = key, setup, time.monotonic()
        self.token = secrets.token_hex(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        args = [str(SERVER), "-m", str(key[0]), "--host", "127.0.0.1", "--port", str(port),
                "--no-webui", "--parallel", "1", "--cache-ram", "0", *tuning.arguments(setup.values, setup.plan, setup.card and setup.card[0])]
        env = _env()
        env["LLAMA_API_KEY"] = self.token
        # Start suspended so even a bad estimate cannot allocate beyond the job's hard limit.
        j, p = win32job, win32process
        self.job = j.CreateJobObject(None, "")
        limits = j.QueryInformationJobObject(self.job, j.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] = j.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | j.JOB_OBJECT_LIMIT_PROCESS_MEMORY
        limits["ProcessMemoryLimit"] = setup.plan["total"]
        j.SetInformationJobObject(self.job, j.JobObjectExtendedLimitInformation, limits)
        flags = NO_WINDOW | p.CREATE_SUSPENDED | p.BELOW_NORMAL_PRIORITY_CLASS | p.CREATE_UNICODE_ENVIRONMENT
        self.proc, thread, _, _ = p.CreateProcess(str(SERVER), subprocess.list2cmdline(args), None, None, False,
                                                  flags, env, str(SERVER.parent), p.STARTUPINFO())
        try:
            j.AssignProcessToJobObject(self.job, self.proc)
            p.ResumeThread(thread)
        except Exception:
            p.TerminateProcess(self.proc, 1)
            raise
        asyncio.get_running_loop().call_later(2, self.watch)

    def watch(self):
        # Protect other apps if free memory shrinks after the initial check, even between turns.
        if _worker is self and self.alive():
            rest = tuning.settle(self.setup.groups, saved.get(self.setup.id) or {})["unload"]
            if _budget() < 0 or rest and not _lock.locked() and time.monotonic() - self.used > rest * 60:
                self.job.Close()
            else:
                asyncio.get_running_loop().call_later(2, self.watch)

    def alive(self):
        return win32event.WaitForSingleObject(self.proc, 0) == win32event.WAIT_TIMEOUT

    def resident(self):
        return win32process.GetProcessMemoryInfo(self.proc)["WorkingSetSize"]

    def progress(self):
        took = win32process.GetProcessMemoryInfo(self.proc)
        return took["PagefileUsage" if self.setup.plan["layers"] else "WorkingSetSize"] / self.key[1]


async def shutdown():
    global _worker
    worker, _worker = _worker, None
    if worker:
        if worker.job:
            worker.job.Close()
        await asyncio.to_thread(win32event.WaitForSingleObject, worker.proc, 5000)


async def _stream(client, messages, setup):
    # If the template overflows the context, drop whole exchanges as the settings say and retry.
    v = setup.values
    first = [dict(role="system", content=v["instructions"])] if v["instructions"].strip() else []
    messages, ended = list(messages), ""
    while True:
        payload = dict(messages=first + messages, stream=True, stream_options={"include_usage": True}, **tuning.request(v, setup.mine))
        async with client.post("/v1/chat/completions", json=payload, allow_redirects=False) as response:
            if response.status in (400, 413):
                if "context" in (await response.text()).lower():
                    if fewer := tuning.shorten(messages, v["overflow"]):
                        messages = fewer
                        continue
                    if len(messages) > 2:
                        raise RuntimeError("This chat no longer fits the model. Raise its context length in Settings, Local models, or start a new chat.")
                    raise RuntimeError("Message too long for this local model. Shorten it, or raise the context length in Settings, Local models.")
            if response.status != 200:
                raise RuntimeError("Local model rejected the chat. Check its chat template.")
            tokens = None
            async for line in response.content:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                event = json.loads(data)
                if event.get("usage"):
                    tokens = event["usage"]["completion_tokens"]
                for choice in event.get("choices", []):
                    ended = choice.get("finish_reason") or ended
                    if think := choice.get("delta", {}).get("reasoning_content"):
                        yield {"think": think}
                    if text := choice.get("delta", {}).get("content"):
                        yield {"text": text}
            if tokens is None:
                raise RuntimeError("Local model stopped before finishing its response.")
            yield {"tokens": tokens}
            if ended == "length":
                yield {"cut": f"The reply reached its limit of {v['max_tokens']:,} tokens. Longest reply in Settings, Local models, raises it."
                       if 0 < v["max_tokens"] <= tokens else "The context is full, so the reply stopped. Context length in Settings, Local models, raises it."}
            return


async def generate(model_id, messages):
    global _worker
    async with _lock:
        key, setup, problem = await asyncio.to_thread(_lookup, model_id)
        if problem:
            raise RuntimeError(problem)
        if not _worker or not _worker.alive() or not _same(_worker, key, setup):
            await shutdown()
            key, setup, problem = await asyncio.to_thread(_lookup, model_id, 0)       # what is free now that the last one is gone
            if problem:
                raise RuntimeError(problem)
            try:
                _worker = _Worker(key, setup)
            except (OSError, win32api.error) as e:
                raise RuntimeError("Windows could not start the local model engine safely.") from e
        worker = _worker
        try:
            headers = {"Authorization": "Bearer " + worker.token}
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=3, sock_read=180)
            async with aiohttp.ClientSession(worker.url, headers=headers, timeout=timeout) as client:
                deadline, progress = time.monotonic() + 300, 0
                while not worker.ready:
                    if not worker.job or _budget() < 0:
                        raise RuntimeError("Not enough free RAM. Local model stopped.")
                    if not worker.alive() or time.monotonic() > deadline:
                        raise RuntimeError("Local model failed to start. Check GGUF compatibility and available RAM.")
                    progress = max(progress, min(0.95, worker.progress()))
                    yield {"progress": progress}
                    try:
                        async with client.get("/health", timeout=2, allow_redirects=False) as response:
                            if response.status == 200 and worker.alive():
                                worker.ready = True
                                break
                    except (aiohttp.ClientError, TimeoutError):
                        pass
                    await asyncio.sleep(0.25)
                yield {"progress": 1}
                async for event in _stream(client, messages, setup):
                    yield event
        except (aiohttp.ClientError, TimeoutError) as e:
            raise RuntimeError("Local model stopped responding. Check available RAM and try again.") from e
        finally:
            worker.used = time.monotonic()
            if not worker.ready or not worker.alive():
                await shutdown()
