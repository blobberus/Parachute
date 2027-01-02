"""One private, CPU-only llama.cpp worker shared by local chats. Browsing only reads GGUF headers."""
import asyncio
import hashlib
import json
import math
import os
import secrets
import socket
import stat
import struct
import subprocess
import time
from functools import lru_cache
from pathlib import Path

import aiohttp
import win32api
import win32event
import win32job
import win32process

from .config import DATA, NO_WINDOW

MODELS = DATA / "models"
SERVER = DATA / "llama" / "llama-server.exe"
GIB = 1 << 30
CONTEXT = 4096
_lock = asyncio.Lock()
_worker = None


@lru_cache(maxsize=256)
def _header(path, size, modified):
    """GGUF v2/v3. Count tensor dimensions without mapping any weights, even for tokenizer arrays."""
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
                    skip(read("Q")[0])
            else:
                skip(sizes[kind] * count)
        params = 0
        for _ in range(tensors):
            skip(read("Q")[0])
            dims, = read("I")
            if not 1 <= dims <= 4:
                raise ValueError
            params += math.prod(read("Q" * dims))
            skip(12)
        if not params or f.tell() >= size:
            raise ValueError
        return f"{params / 1e9:.3g}B" if params >= 1e9 else f"{params / 1e6:.3g}M"


def _budget():
    mem = win32api.GlobalMemoryStatusEx()
    # Keep RAM for Windows, existing chats and other apps. Commit can be tighter than free RAM.
    return min(mem["AvailPhys"] - max(3 * GIB, mem["TotalPhys"] // 5), mem["AvailPageFile"] - 2 * GIB)


def _required(size):
    # Unmapped weights, a conservative allowance for KV cache, scratch and runtime overhead.
    return size + max(3 * GIB, size // 3)


def _check(key, size):
    if not SERVER.is_file():
        return "Install the local model engine in Settings."
    budget = _budget()
    worker = _worker
    if worker and worker.alive():
        if worker.key == key:
            return "" if budget > 0 else "Not enough free RAM to continue safely."
        budget += worker.resident()
    need = _required(size)
    if need > budget:
        return f"Not enough RAM. Need {need / GIB:.1f} GB, {max(0, budget) / GIB:.1f} GB safely available."
    return ""


def _files():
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
                key = (path, info.st_size, info.st_mtime_ns)
                try:
                    params = _header(*key)
                    problem = _check(key, info.st_size)
                except (ValueError, struct.error, OverflowError):
                    params, problem = "", "Invalid or unsupported GGUF header."
                worker = _worker
                yield key, dict(id=ident, name=path.stem, parameters=params, reason=problem,
                                loaded=bool(worker and worker.key == key and worker.alive() and worker.ready))
            except OSError:
                continue


def catalog():
    return [row for key, row in _files()]


def _lookup(model_id):
    return next(((key, row["reason"]) for key, row in _files() if row["id"] == model_id),
                (None, "Model unavailable. Check the local models folder in Settings."))


def reason(model_id):
    return _lookup(model_id)[1]


class _Worker:
    ready = False

    def __init__(self, key):
        self.key = key
        self.token = secrets.token_hex(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        available, _ = win32process.GetProcessAffinityMask(win32api.GetCurrentProcess())
        threads = max(1, available.bit_count() // 2)
        args = [str(SERVER), "-m", str(key[0]), "--host", "127.0.0.1", "--port", str(port),
                "--no-webui", "--parallel", "1", "--load-mode", "none", "--n-gpu-layers", "0", "--cache-ram", "0",
                "--ctx-size", str(CONTEXT), "--threads", str(threads), "--threads-batch", str(threads)]
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
        env["LLAMA_API_KEY"] = self.token
        # Start suspended so even a bad estimate cannot allocate beyond the job's hard limit.
        j, p = win32job, win32process
        self.job = j.CreateJobObject(None, "")
        limits = j.QueryInformationJobObject(self.job, j.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] = j.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | j.JOB_OBJECT_LIMIT_PROCESS_MEMORY
        limits["ProcessMemoryLimit"] = _required(key[1])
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
            if _budget() < 0:
                self.job.Close()
            else:
                asyncio.get_running_loop().call_later(2, self.watch)

    def alive(self):
        return win32event.WaitForSingleObject(self.proc, 0) == win32event.WAIT_TIMEOUT

    def resident(self):
        return win32process.GetProcessMemoryInfo(self.proc)["WorkingSetSize"]


async def shutdown():
    global _worker
    worker, _worker = _worker, None
    if worker:
        if worker.job:
            worker.job.Close()
        await asyncio.to_thread(win32event.WaitForSingleObject, worker.proc, 5000)


async def _stream(client, messages):
    # If the template overflows the context, drop the oldest whole exchange and retry.
    messages = list(messages)
    while True:
        payload = dict(messages=messages, stream=True, stream_options={"include_usage": True}, max_tokens=1024)
        async with client.post("/v1/chat/completions", json=payload, allow_redirects=False) as response:
            if response.status in (400, 413):
                if "context" in (await response.text()).lower():
                    if len(messages) > 2:
                        messages = messages[2 * max(1, len(messages) // 4):]
                        continue
                    raise RuntimeError("Message too long for this local model. Shorten it and try again.")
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
                    text = choice.get("delta", {}).get("content")
                    if text:
                        yield {"text": text}
            if tokens is None:
                raise RuntimeError("Local model stopped before finishing its response.")
            yield {"tokens": tokens}
            return


async def generate(model_id, messages):
    global _worker
    async with _lock:
        key, problem = await asyncio.to_thread(_lookup, model_id)
        if problem:
            raise RuntimeError(problem)
        if not _worker or _worker.key != key or not _worker.alive():
            await shutdown()
            problem = _check(key, key[1])
            if problem:
                raise RuntimeError(problem)
            try:
                _worker = _Worker(key)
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
                    progress = max(progress, min(0.95, worker.resident() / key[1]))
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
                async for event in _stream(client, messages):
                    yield event
        except (aiohttp.ClientError, TimeoutError) as e:
            raise RuntimeError("Local model stopped responding. Check available RAM and try again.") from e
        finally:
            if not worker.ready or not worker.alive():
                await shutdown()
