from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path

from PIL import Image

from memegen.services.media.common import (
    MediaValidationError,
    _decode_rgba_image,
    _matches_supported_document,
    parse_meme_text,
    render_text_overlay,
)
from memegen.services.media.ffmpeg import (
    FFMPEG_TIMEOUT_SECONDS,
    _run_ffmpeg_overlay,
    _run_subprocess,
)

MAX_STICKER_FILE_BYTES = 10 * 1024 * 1024  # 10 MB download cap
MAX_STICKER_DIMENSION = 512
MAX_STICKER_OUTPUT_BYTES = 512 * 1024  # Telegram static sticker limit
MAX_VIDEO_STICKER_OUTPUT_BYTES = 256 * 1024  # Telegram video sticker limit
MAX_VIDEO_STICKER_DURATION_SECONDS = 2.8
MAX_STICKER_FPS = 12

_SUPPORTED_STICKER_FORMATS = frozenset({"WEBP", "PNG", "JPEG"})
SUPPORTED_VIDEO_STICKER_MIME_TYPES = frozenset(
    {
        "image/gif",
        "video/mp4",
        "video/webm",
        "video/quicktime",
        "video/x-matroska",
        "video/x-m4v",
        "video/3gpp",
    }
)
SUPPORTED_VIDEO_STICKER_EXTENSIONS = frozenset(
    {".gif", ".mp4", ".webm", ".mov", ".mkv", ".m4v", ".3gp"}
)


def is_supported_video_sticker_document(
    mime_type: str | None,
    file_name: str | None,
) -> bool:
    """Return True if a Telegram document represents a GIF, MP4, or WebM for sticker mode."""
    return _matches_supported_document(
        mime_type,
        file_name,
        SUPPORTED_VIDEO_STICKER_MIME_TYPES,
        SUPPORTED_VIDEO_STICKER_EXTENSIONS,
    )


def render_sticker_meme(
    sticker_bytes: bytes,
    top_text: str | None = None,
    bottom_text: str | None = None,
) -> bytes:
    """Decode a static sticker/photo, scale longest side to 512px, draw text, encode WebP."""
    rgba = _decode_rgba_image(
        sticker_bytes,
        allowed_formats=_SUPPORTED_STICKER_FORMATS,
        max_bytes=MAX_STICKER_FILE_BYTES,
        label="sticker",
        unsupported_msg="Not a supported static sticker.",
    )

    # Telegram requires one side of a static sticker to be 512px (other <= 512px).
    longest = max(rgba.width, rgba.height)
    if longest != MAX_STICKER_DIMENSION:
        scale = MAX_STICKER_DIMENSION / longest
        target_w = max(1, min(MAX_STICKER_DIMENSION, round(rgba.width * scale)))
        target_h = max(1, min(MAX_STICKER_DIMENSION, round(rgba.height * scale)))
        rgba = rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)

    overlay = render_text_overlay(rgba.width, rgba.height, top_text, bottom_text)
    composited = Image.alpha_composite(rgba, overlay)

    for quality in (85, 75, 60, 45):
        output = BytesIO()
        composited.save(output, format="WEBP", quality=quality, method=4)
        encoded = output.getvalue()
        if len(encoded) <= MAX_STICKER_OUTPUT_BYTES:
            return encoded

    raise MediaValidationError("Rendered sticker exceeds Telegram's 512 KB limit.")


async def create_sticker_meme(sticker_bytes: bytes, raw_text: str) -> bytes:
    """Validate text and render a transparent 512px WebP sticker off the event loop."""
    top_text, bottom_text = parse_meme_text(raw_text)
    return await asyncio.to_thread(render_sticker_meme, sticker_bytes, top_text, bottom_text)


async def create_video_sticker_meme(
    video_bytes: bytes,
    raw_text: str,
    source_ext: str = ".webm",
) -> bytes:
    """Convert a GIF, MP4, or WebM sticker into a <=2.8s <=256KB 512px VP9 WebM sticker."""

    async def _encode(
        input_path: Path,
        overlay_path: Path,
        output_path: Path,
        out_w: int,
        out_h: int,
    ) -> bytes:
        filter_complex = (
            f"[0:v]fps={MAX_STICKER_FPS},scale={out_w}:{out_h}:flags=fast_bilinear,setsar=1[bg];"
            "[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
        )
        for bitrate in ("220k", "110k", "64k"):
            await _run_subprocess(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(input_path),
                    "-i",
                    str(overlay_path),
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "[v]",
                    "-t",
                    str(MAX_VIDEO_STICKER_DURATION_SECONDS),
                    "-an",
                    "-c:v",
                    "libvpx-vp9",
                    "-deadline",
                    "realtime",
                    "-cpu-used",
                    "8",
                    "-b:v",
                    bitrate,
                    "-threads",
                    "1",
                    str(output_path),
                ],
                timeout=FFMPEG_TIMEOUT_SECONDS,
                missing_msg="ffmpeg is not installed on the server.",
            )
            if output_path.exists() and 0 < output_path.stat().st_size <= MAX_VIDEO_STICKER_OUTPUT_BYTES:
                return output_path.read_bytes()

        raise MediaValidationError("Rendered video sticker exceeds Telegram's 256 KB limit.")

    return await _run_ffmpeg_overlay(
        video_bytes,
        raw_text,
        source_ext=source_ext,
        allowed_exts=SUPPORTED_VIDEO_STICKER_EXTENSIONS,
        default_ext=".webm",
        max_bytes=MAX_STICKER_FILE_BYTES,
        max_dim=MAX_STICKER_DIMENSION,
        fill_longest=True,
        max_probe_duration=None,
        output_ext=".webm",
        build_encode_args=_encode,
    )
