from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from memegen.services.media import (
    MAX_STICKER_DIMENSION,
    MAX_STICKER_FILE_BYTES,
    MAX_STICKER_OUTPUT_BYTES,
    MAX_VIDEO_STICKER_OUTPUT_BYTES,
    MediaValidationError,
    create_sticker_meme,
    create_video_sticker_meme,
    is_supported_video_sticker_document,
    render_sticker_meme,
)


def _make_image_bytes(
    size: tuple[int, int],
    fmt: str = "PNG",
    mode: str = "RGB",
    color: tuple[int, ...] = (40, 120, 200),
) -> bytes:
    img = Image.new(mode, size, color)
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_render_sticker_meme_scales_to_512_and_preserves_transparency() -> None:
    img = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    for x in range(150, 250):
        for y in range(100, 200):
            img.putpixel((x, y), (200, 50, 50, 255))
    buf = BytesIO()
    img.save(buf, format="WEBP")

    out = render_sticker_meme(buf.getvalue(), "TOP", "BOTTOM")
    assert len(out) <= MAX_STICKER_OUTPUT_BYTES
    with Image.open(BytesIO(out)) as result:
        assert result.format == "WEBP"
        assert result.size == (MAX_STICKER_DIMENSION, 384)
        rgba = result.convert("RGBA")
        assert rgba.getpixel((5, 190))[3] <= 5


def test_render_sticker_meme_scales_portrait_and_converts_jpeg_and_rejects_gif() -> None:
    portrait = _make_image_bytes((300, 600), fmt="PNG", mode="RGBA", color=(20, 40, 60, 255))
    out = render_sticker_meme(portrait, "Tall sticker")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "WEBP"
        assert result.size == (256, MAX_STICKER_DIMENSION)

    jpg = _make_image_bytes((800, 600), fmt="JPEG")
    out_jpg = render_sticker_meme(jpg, "Photo to sticker")
    with Image.open(BytesIO(out_jpg)) as result:
        assert result.format == "WEBP"
        assert result.size == (MAX_STICKER_DIMENSION, 384)

    gif_bytes = _make_image_bytes((100, 100), fmt="GIF", mode="P", color=1)
    with pytest.raises(MediaValidationError, match="Not a supported static sticker"):
        render_sticker_meme(gif_bytes, "hi")

    with pytest.raises(MediaValidationError, match="too large"):
        render_sticker_meme(b"x" * (MAX_STICKER_FILE_BYTES + 1), "hi")


async def test_create_sticker_meme_async() -> None:
    raw = _make_image_bytes((512, 512), fmt="WEBP", mode="RGBA", color=(0, 0, 0, 0))
    out = await create_sticker_meme(raw, "Sticker | Meme")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "WEBP"
        assert result.size == (MAX_STICKER_DIMENSION, MAX_STICKER_DIMENSION)


def test_is_supported_video_sticker_document() -> None:
    assert is_supported_video_sticker_document("video/webm", "clip.webm") is True
    assert is_supported_video_sticker_document("image/gif", "anim.gif") is True
    assert is_supported_video_sticker_document("application/pdf", "doc.pdf") is False


async def test_create_video_sticker_meme_trims_and_encodes_vp9() -> None:
    ffmpeg_calls: list[tuple[str, ...]] = []

    async def fake_subprocess(*args: str, **_kwargs):
        proc = MagicMock()
        proc.returncode = 0
        if args[0] == "ffprobe":
            payload = json.dumps({"streams": [{"width": 300, "height": 200, "duration": "10.0"}]})
            proc.communicate = AsyncMock(return_value=(payload.encode(), b""))
            return proc

        ffmpeg_calls.append(args)
        Path(args[-1]).write_bytes(b"fake-vp9-webm")
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=fake_subprocess,
    ):
        out = await create_video_sticker_meme(b"raw-gif", "Fast | Sticker", source_ext=".gif")

    assert out == b"fake-vp9-webm"
    assert len(ffmpeg_calls) == 1
    cmd = ffmpeg_calls[0]
    assert "-c:v" in cmd and "libvpx-vp9" in cmd
    assert "-deadline" in cmd and "realtime" in cmd
    assert "-cpu-used" in cmd and "8" in cmd
    assert "-threads" in cmd and "1" in cmd
    assert "-t" in cmd and "2.8" in cmd
    assert "fps=12,scale=512:340:flags=fast_bilinear" in cmd[cmd.index("-filter_complex") + 1]


async def test_create_video_sticker_meme_retries_bitrate_and_enforces_256kb() -> None:
    attempt = 0

    async def retry_subprocess(*args: str, **_kwargs):
        nonlocal attempt
        proc = MagicMock()
        proc.returncode = 0
        if args[0] == "ffprobe":
            payload = json.dumps({"streams": [{"width": 512, "height": 512}]})
            proc.communicate = AsyncMock(return_value=(payload.encode(), b""))
            return proc

        attempt += 1
        out_path = Path(args[-1])
        if attempt == 1:
            out_path.write_bytes(b"x" * (MAX_VIDEO_STICKER_OUTPUT_BYTES + 100))
        else:
            out_path.write_bytes(b"ok-under-256kb")
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=retry_subprocess,
    ):
        out = await create_video_sticker_meme(b"raw-webm", "Retry")

    assert out == b"ok-under-256kb"
    assert attempt == 2

    async def always_too_big(*args: str, **_kwargs):
        proc = MagicMock()
        proc.returncode = 0
        if args[0] == "ffprobe":
            payload = json.dumps({"streams": [{"width": 512, "height": 512}]})
            proc.communicate = AsyncMock(return_value=(payload.encode(), b""))
            return proc
        Path(args[-1]).write_bytes(b"x" * (MAX_VIDEO_STICKER_OUTPUT_BYTES + 100))
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=always_too_big,
    ):
        with pytest.raises(MediaValidationError, match="256 KB"):
            await create_video_sticker_meme(b"raw-webm", "Too big")
