from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from memegen.services.media import (
    MAX_GIF_CONCURRENT_JOBS,
    MAX_GIF_DIMENSION,
    MAX_GIF_DURATION_SECONDS,
    MAX_GIF_FILE_BYTES,
    MediaValidationError,
    compute_even_scaled_dimensions,
    create_gif_meme,
    is_supported_gif_document,
)


@pytest.mark.parametrize(
    ("mime", "name", "expected"),
    [
        ("image/gif", "anim.gif", True),
        ("video/mp4", "clip.mp4", True),
        ("application/octet-stream", "clip.GIF", True),
        ("application/octet-stream", "clip.mp4", True),
        ("image/png", "pic.png", False),
        ("video/webm", "clip.webm", True),
        ("video/quicktime", "clip.mov", True),
        ("application/pdf", "doc.pdf", False),
        (None, "unknown.bin", False),
    ],
)
def test_is_supported_gif_document(mime: str | None, name: str, expected: bool) -> None:
    assert is_supported_gif_document(mime, name) is expected


@pytest.mark.parametrize(
    ("w", "h", "expected"),
    [
        (399, 201, (398, 200)),
        (1920, 1080, (MAX_GIF_DIMENSION, 270)),
        (900, 1600, (270, MAX_GIF_DIMENSION)),
        (480, 480, (480, 480)),
    ],
)
def test_compute_even_scaled_dimensions(
    w: int, h: int, expected: tuple[int, int]
) -> None:
    assert compute_even_scaled_dimensions(w, h) == expected


def test_compute_even_scaled_dimensions_fill_longest_and_invalid() -> None:
    assert compute_even_scaled_dimensions(300, 200, max_dim=512, fill_longest=True) == (512, 340)
    with pytest.raises(MediaValidationError):
        compute_even_scaled_dimensions(0, 100)


async def test_create_gif_meme_rejects_empty_and_oversized() -> None:
    with pytest.raises(MediaValidationError, match="Empty"):
        await create_gif_meme(b"", "hi")

    with pytest.raises(MediaValidationError, match="too large"):
        await create_gif_meme(b"x" * (MAX_GIF_FILE_BYTES + 1), "hi")


async def test_create_gif_meme_runs_ffprobe_and_ffmpeg_with_bounded_concurrency() -> None:
    calls: list[tuple[str, ...]] = []
    active_ffmpeg = 0
    max_active_ffmpeg = 0

    async def fake_subprocess(*args: str, **_kwargs):
        nonlocal active_ffmpeg, max_active_ffmpeg
        calls.append(args)
        binary = args[0]
        proc = MagicMock()
        proc.returncode = 0

        if binary == "ffprobe":
            probe_json = json.dumps(
                {"streams": [{"width": 1001, "height": 501, "duration": "3.5"}]}
            ).encode()
            proc.communicate = AsyncMock(return_value=(probe_json, b""))
            return proc

        assert binary == "ffmpeg"
        active_ffmpeg += 1
        max_active_ffmpeg = max(max_active_ffmpeg, active_ffmpeg)
        await asyncio.sleep(0.02)
        active_ffmpeg -= 1

        overlay_idx = args.index("-i", args.index("-i") + 1) + 1
        overlay_path = Path(args[overlay_idx])
        with Image.open(overlay_path) as ov:
            assert ov.format == "PNG"
            assert ov.mode == "RGBA"
            assert ov.size == (MAX_GIF_DIMENSION, 240)

        output_path = Path(args[-1])
        output_path.write_bytes(b"fake-mp4-output")
        proc.communicate = AsyncMock(return_value=(b"", b""))
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=fake_subprocess,
    ):
        results = await asyncio.gather(
            create_gif_meme(b"gif-1", "Top | Bottom", source_ext=".gif"),
            create_gif_meme(b"gif-2", "Second", source_ext=".mp4"),
            create_gif_meme(b"gif-3", "Third", source_ext=".gif"),
        )

    assert results == [b"fake-mp4-output", b"fake-mp4-output", b"fake-mp4-output"]
    assert max_active_ffmpeg <= MAX_GIF_CONCURRENT_JOBS

    ffmpeg_calls = [c for c in calls if c[0] == "ffmpeg"]
    assert len(ffmpeg_calls) == 3
    sample = ffmpeg_calls[0]
    assert "-preset" in sample and "veryfast" in sample
    assert "-threads" in sample and "1" in sample
    assert "-an" in sample
    assert "-movflags" in sample and "+faststart" in sample


async def test_create_gif_meme_rejects_long_duration_and_missing_binary() -> None:
    async def long_probe(*args: str, **_kwargs):
        proc = MagicMock()
        proc.returncode = 0
        payload = json.dumps(
            {
                "streams": [
                    {"width": 400, "height": 400, "duration": str(MAX_GIF_DURATION_SECONDS + 2)}
                ]
            }
        ).encode()
        proc.communicate = AsyncMock(return_value=(payload, b""))
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=long_probe,
    ):
        with pytest.raises(MediaValidationError, match="too long"):
            await create_gif_meme(b"gif-bytes", "Too long")

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=FileNotFoundError("ffprobe"),
    ):
        with pytest.raises(RuntimeError, match="ffprobe is not installed"):
            await create_gif_meme(b"gif-bytes", "Missing binary")


async def test_create_gif_meme_handles_timeout_and_kills_process() -> None:
    async def hanging_subprocess(*args: str, **_kwargs):
        proc = MagicMock()
        proc.kill = MagicMock()
        proc.wait = AsyncMock()
        if args[0] == "ffprobe":
            proc.returncode = 0
            proc.communicate = AsyncMock(
                return_value=(json.dumps({"streams": [{"width": 320, "height": 240}]}).encode(), b"")
            )
            return proc
        proc.communicate = AsyncMock(side_effect=TimeoutError)
        return proc

    with patch(
        "memegen.services.media.ffmpeg.asyncio.create_subprocess_exec",
        side_effect=hanging_subprocess,
    ):
        with pytest.raises(MediaValidationError, match="timed out"):
            await create_gif_meme(b"gif-bytes", "Timeout")
