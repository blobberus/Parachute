"""Pictures sent in a chat: only real PNG, JPEG, GIF or WebP reach Claude, and at most 20 of them."""
import base64

import pytest

from server import images

PNG = {"type": "image/png", "data": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\0" * 20).decode()}
JPEG = {"type": "image/jpeg", "data": base64.b64encode(b"\xff\xd8\xff\xe0" + b"\0" * 20).decode()}


def test_pictures_are_checked():
    assert [e for e, _ in images.check([PNG, JPEG])] == ["png", "jpg"]
    for bad in ({**JPEG, "type": "image/heic"}, {**PNG, "type": "image/jpeg"}, {**PNG, "data": "not base64!"}, {"type": "image/png"}):
        with pytest.raises(ValueError):
            images.check([PNG, bad])


def test_twenty_pictures_at_most_and_none_unchecked():
    assert len(images.check([JPEG] * 20)) == 20
    with pytest.raises(ValueError, match="20"):
        images.check([JPEG] * 20 + [{"type": "image/png", "data": "anything"}])   # the 21st used to reach Claude unchecked
