from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from memegen.services.media import (
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_FILE_BYTES,
    MediaValidationError,
    create_image_meme,
    render_image_meme,
)


def _make_image_bytes(
    size: tuple[int, int],
    fmt: str = "PNG",
    mode: str = "RGB",
    color: tuple[int, ...] = (40, 120, 200),
    exif_orientation: int | None = None,
) -> bytes:
    img = Image.new(mode, size, color)
    kwargs: dict[str, object] = {"format": fmt}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[274] = exif_orientation
        kwargs["exif"] = exif.tobytes()
    buf = BytesIO()
    img.save(buf, **kwargs)
    return buf.getvalue()


def test_render_image_meme_shrinks_landscape_preserving_ratio() -> None:
    raw = _make_image_bytes((2560, 1440), fmt="PNG", mode="RGBA", color=(10, 20, 30, 128))
    out = render_image_meme(raw, "TOP TEXT", "BOTTOM TEXT")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "JPEG"
        assert result.size == (MAX_IMAGE_DIMENSION, 720)


def test_render_image_meme_shrinks_portrait_preserving_ratio() -> None:
    raw = _make_image_bytes((1000, 2000), fmt="WEBP")
    out = render_image_meme(raw, "Portrait meme")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "JPEG"
        assert result.size == (640, MAX_IMAGE_DIMENSION)


def test_render_image_meme_keeps_small_dimensions_and_fixes_exif() -> None:
    raw = _make_image_bytes((200, 400), fmt="JPEG", exif_orientation=6)
    out = render_image_meme(raw, "Rotated image with a long sentence to wrap cleanly")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "JPEG"
        assert result.size == (400, 200)


def test_render_image_meme_rejects_gif_corrupt_and_oversized() -> None:
    gif_bytes = _make_image_bytes((100, 100), fmt="GIF", mode="P", color=1)
    with pytest.raises(MediaValidationError, match="Not a supported image"):
        render_image_meme(gif_bytes, "hi")

    with pytest.raises(MediaValidationError):
        render_image_meme(b"not-an-image", "hi")

    with pytest.raises(MediaValidationError, match="too large"):
        render_image_meme(b"x" * (MAX_IMAGE_FILE_BYTES + 1), "hi")


async def test_create_image_meme_async() -> None:
    raw = _make_image_bytes((800, 600), fmt="JPEG")
    out = await create_image_meme(raw, "Top | Bottom")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "JPEG"
        assert result.size == (800, 600)
