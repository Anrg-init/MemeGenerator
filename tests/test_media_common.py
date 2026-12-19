from __future__ import annotations

import pytest

from memegen.services.media import (
    MAX_MEME_TEXT_LENGTH,
    MediaValidationError,
    is_supported_image_document,
    parse_meme_text,
)


def test_parse_meme_text_variants() -> None:
    assert parse_meme_text("Hello world") == ("Hello world", None)
    assert parse_meme_text("Top | Bottom") == ("Top", "Bottom")
    assert parse_meme_text("| Bottom only") == (None, "Bottom only")
    assert parse_meme_text("Top only |") == ("Top only", None)


@pytest.mark.parametrize("bad_text", ["", "   ", " | ", "x" * (MAX_MEME_TEXT_LENGTH + 1)])
def test_parse_meme_text_rejects_invalid(bad_text: str) -> None:
    with pytest.raises(MediaValidationError):
        parse_meme_text(bad_text)


@pytest.mark.parametrize(
    ("mime", "name", "expected"),
    [
        ("image/jpeg", "pic.jpg", True),
        ("image/png", "pic.png", True),
        ("image/webp", "pic.webp", True),
        ("application/octet-stream", "photo.JPG", True),
        ("image/gif", "anim.gif", False),
        ("image/svg+xml", "icon.svg", False),
        ("application/pdf", "doc.pdf", False),
        ("image/heic", "iphone.heic", False),
        (None, "unknown.bin", False),
    ],
)
def test_is_supported_image_document(mime: str | None, name: str, expected: bool) -> None:
    assert is_supported_image_document(mime, name) is expected
