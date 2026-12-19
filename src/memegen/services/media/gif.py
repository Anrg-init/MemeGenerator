from __future__ import annotations

from pathlib import Path

from memegen.services.media.common import MediaValidationError, _matches_supported_document
from memegen.services.media.ffmpeg import (
    FFMPEG_TIMEOUT_SECONDS,
    MAX_GIF_DIMENSION,
    MAX_GIF_DURATION_SECONDS,
    _run_ffmpeg_overlay,
    _run_subprocess,
)

MAX_GIF_FILE_BYTES = 10 * 1024 * 1024  # 10 MB

SUPPORTED_GIF_MIME_TYPES = frozenset(
    {
        "image/gif",
        "video/mp4",
        "video/quicktime",
        "video/webm",
        "video/x-matroska",
        "video/x-m4v",
        "video/3gpp",
    }
)
SUPPORTED_GIF_EXTENSIONS = frozenset({".gif", ".mp4", ".mov", ".webm", ".mkv", ".m4v", ".3gp"})


def is_supported_gif_document(
    mime_type: str | None,
    file_name: str | None,
) -> bool:
    """Return True if a Telegram document represents a GIF or MP4 animation."""
    return _matches_supported_document(
        mime_type,
        file_name,
        SUPPORTED_GIF_MIME_TYPES,
        SUPPORTED_GIF_EXTENSIONS,
    )


async def create_gif_meme(
    gif_bytes: bytes,
    raw_text: str,
    source_ext: str = ".mp4",
) -> bytes:
    """Render meme text onto a GIF/MP4 using Pillow overlay + fast bounded FFmpeg."""

    async def _encode(
        input_path: Path,
        overlay_path: Path,
        output_path: Path,
        out_w: int,
        out_h: int,
    ) -> bytes:
        filter_complex = (
            f"[0:v]scale={out_w}:{out_h}:flags=fast_bilinear,setsar=1[bg];"
            "[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
        )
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
                str(int(MAX_GIF_DURATION_SECONDS)),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "24",
                "-threads",
                "1",
                "-movflags",
                "+faststart",
                str(output_path),
            ],
            timeout=FFMPEG_TIMEOUT_SECONDS,
            missing_msg="ffmpeg is not installed on the server.",
        )
        if not output_path.exists() or output_path.stat().st_size == 0:
            raise MediaValidationError("Failed to generate GIF meme output.")
        return output_path.read_bytes()

    return await _run_ffmpeg_overlay(
        gif_bytes,
        raw_text,
        source_ext=source_ext,
        allowed_exts=SUPPORTED_GIF_EXTENSIONS,
        default_ext=".mp4",
        max_bytes=MAX_GIF_FILE_BYTES,
        max_dim=MAX_GIF_DIMENSION,
        fill_longest=False,
        max_probe_duration=MAX_GIF_DURATION_SECONDS,
        output_ext=".mp4",
        build_encode_args=_encode,
    )
