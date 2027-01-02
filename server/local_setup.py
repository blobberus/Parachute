"""Optional Windows CPU engine. Only an explicit desktop action downloads code."""
import hashlib
import io
import platform
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from .local_models import SERVER

URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13895/llama-b13895-bin-win-cpu-x64.zip"
SHA256 = "9e87a9f60fbe5dede619faf3e40b4926008b3c6f6c8e9438ec98ce192b1e9fe4"
_lock = threading.Lock()


def ready():
    return SERVER.is_file()


def install():
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("The bundled CPU engine requires x64 Windows.")
    with _lock:
        if ready():
            return
        with urllib.request.urlopen(URL, timeout=90) as response:
            data = response.read(32 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise ValueError("Engine download failed verification. Try again.")
        with tempfile.TemporaryDirectory(dir=SERVER.parent.parent) as tmp:
            folder = Path(tmp) / "llama"
            folder.mkdir()
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for name in archive.namelist():
                    if name == SERVER.name or name.endswith(".dll") or name.startswith("LICENSE"):
                        archive.extract(name, folder)
            if not (folder / SERVER.name).is_file():
                raise ValueError("The download did not contain the local engine.")
            folder.rename(SERVER.parent)
