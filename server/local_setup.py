"""Optional Windows engine, and its part for graphics cards. Only an explicit desktop action downloads code."""
import hashlib
import io
import os
import platform
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from .local_models import SERVER, VULKAN

# Both from one build: a graphics part of another build would not load.
URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13895/llama-b13895-bin-win-cpu-x64.zip"
SHA256 = "9e87a9f60fbe5dede619faf3e40b4926008b3c6f6c8e9438ec98ce192b1e9fe4"
GPU_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13895/llama-b13895-bin-win-vulkan-x64.zip"
GPU_SHA256 = "6ac73346eb5f5f1b561ea5e15e33f1db6199ea00d85c093d8ba399024a752c40"
_lock = threading.Lock()


def ready():
    return SERVER.is_file()


def _fetch(url, sha256):
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read(32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("Engine download failed verification. Try again.")
    return zipfile.ZipFile(io.BytesIO(data))


def install_gpu():
    """Vulkan, which drives NVIDIA, AMD and Intel cards: one library beside the engine, which finds it by itself."""
    with _lock:
        if not ready():
            raise ValueError("Install the engine first.")
        if VULKAN.is_file():
            return
        part = VULKAN.with_suffix(".part")
        with _fetch(GPU_URL, GPU_SHA256) as archive:
            part.write_bytes(archive.read(VULKAN.name))
        os.replace(part, VULKAN)


def install():
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("The bundled CPU engine requires x64 Windows.")
    with _lock:
        if ready():
            return
        archive = _fetch(URL, SHA256)
        with tempfile.TemporaryDirectory(dir=SERVER.parent.parent) as tmp:
            folder = Path(tmp) / "llama"
            folder.mkdir()
            with archive:
                for name in archive.namelist():
                    if name == SERVER.name or name.endswith(".dll") or name.startswith("LICENSE"):
                        archive.extract(name, folder)
            if not (folder / SERVER.name).is_file():
                raise ValueError("The download did not contain the local engine.")
            folder.rename(SERVER.parent)
