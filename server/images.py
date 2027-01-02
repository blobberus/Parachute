"""Pictures sent in chats, kept beside the recording so they can be reopened and marked up."""
import base64
import binascii
import hashlib
import re
import shutil

from .config import DATA

BASE = DATA / "images"
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
NAME = re.compile(r"\b[0-9a-f]{24}\.(?:png|jpg|gif|webp)\b")
MAGIC = {"png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "gif": b"GIF8", "webp": b"RIFF"}


def kind(b):
    """The type of a picture from its first bytes, HEIC from an iPhone included, or ''."""
    if b[4:8] == b"ftyp" and b[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1", b"avif"):
        return "image/avif" if b[8:12] == b"avif" else "image/heic"
    return next((t for t, ext in EXT.items() if b.startswith(MAGIC[ext]) and (ext != "webp" or b[8:12] == b"WEBP")), "")


def check(images):
    """The pictures as (extension, bytes). Raises on anything that is not one."""
    if len(images) > 20:                         # all of them go to Claude, so none may skip the check
        raise ValueError("A message takes at most 20 pictures.")
    out = []
    for i in images:
        ext = EXT.get(i.get("type"))
        try:
            b = base64.b64decode(i.get("data", ""), validate=True)
        except (binascii.Error, ValueError):
            b = b""
        if not ext or not b.startswith(MAGIC[ext]):
            raise ValueError("Use a PNG, JPEG, GIF or WebP image.")
        out.append((ext, b))
    return out


def save(sid, images):
    names = []
    for ext, b in check(images):
        name = f"{hashlib.sha256(b).hexdigest()[:24]}.{ext}"
        (BASE / sid).mkdir(parents=True, exist_ok=True)
        (BASE / sid / name).write_bytes(b)
        names.append(name)
    return names


def keep(sid, content):
    """Saves the pictures in a tool's result and gives their names. One that cannot be kept must never stop the chat."""
    names = []
    for b in content if isinstance(content, list) else []:
        src = b.get("source") or {}
        if b.get("type") == "image" and src.get("type") == "base64" and len(names) < 20:
            try:
                names += save(sid, [{"type": src.get("media_type"), "data": src.get("data", "")}])
            except (ValueError, OSError):
                pass
    return names


def path(sid, name):
    if not re.fullmatch(r"[0-9a-f-]{36}", sid) or not re.fullmatch(r"[0-9a-f]{24}\.(png|jpg|gif|webp)", name):
        raise FileNotFoundError("image")
    p = BASE / sid / name
    if not p.is_file():
        raise FileNotFoundError("image")
    return p


def copy(sid, to):
    if (BASE / sid).is_dir():
        shutil.copytree(BASE / sid, BASE / to, dirs_exist_ok=True)


def forget(sid):
    if re.fullmatch(r"[0-9a-f-]{36}", sid):
        shutil.rmtree(BASE / sid, ignore_errors=True)
