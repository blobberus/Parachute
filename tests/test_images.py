"""Pictures sent in a chat: only real PNG, JPEG, GIF or WebP reach Claude, and at most 20 of them."""
import base64
from types import SimpleNamespace as N

import pytest

from server import images
from server.sessions import Session

PNG = {"type": "image/png", "data": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 20).decode()}
JPEG = {"type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xff\xe0" + b"\0" * 20).decode()}


def test_pictures_are_checked():
    assert [e for e, _ in images.check([PNG, JPEG])] == ["png", "jpg"]
    for bad in ({**JPEG, "type": "image/heic"}, {**PNG, "type": "image/jpeg"}, {**PNG, "data": "not base64!"}, {"type": "image/png"}):
        with pytest.raises(ValueError):
            images.check([PNG, bad])


def test_pictures_in_a_tool_result_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(images, "BASE", tmp_path)
    block = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG["data"]}}
    bad = {"type": "image", "source": {"type": "base64", "media_type": "image/svg+xml", "data": PNG["data"]}}
    sid = "0" * 8 + "-0000-0000-0000-" + "0" * 12
    names = images.keep(sid, [{"type": "text", "text": "a plot"}, bad, block, {"type": "image"}])
    assert len(names) == 1 and images.path(sid, names[0]).read_bytes().startswith(b"\x89PNG")
    assert images.keep(sid, "only words") == images.keep(sid, None) == []
    seen = []
    said = [{"type": "tool_result", "tool_use_id": "a", "content": [block]}, {"type": "tool_result", "tool_use_id": "b", "content": "words"}]
    Session.tool_results(N(id=sid, record=lambda **e: seen.append(e)), {"message": {"content": said}}, None)
    assert seen[0]["images"] == names and "images" not in seen[1]


def test_twenty_pictures_at_most_and_none_unchecked():
    assert len(images.check([JPEG] * 20)) == 20
    with pytest.raises(ValueError, match="20"):
        images.check([JPEG] * 20 + [{"type": "image/png", "data": "anything"}])   # the 21st used to reach Claude unchecked
