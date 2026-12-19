from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from weakref import WeakKeyDictionary

from memegen.services.media.common import (
    MediaValidationError,
    parse_meme_text,
    render_text_overlay,
)

MAX_GIF_DIMENSION = 720
MAX_GIF_DURATION_SECONDS = 15.0
MAX_GIF_CONCURRENT_JOBS = 2
FFPROBE_TIMEOUT_SECONDS = 10.0
FFMPEG_TIMEOUT_SECONDS = 45.0

_GIF_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    WeakKeyDictionary()
)


def _get_gif_semaphore() -> asyncio.Semaphore:
    """Return a per-event-loop semaphore capping concurrent FFmpeg jobs."""
    loop = asyncio.get_running_loop()
    sem = _GIF_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(MAX_GIF_CONCURRENT_JOBS)
        _GIF_SEMAPHORES[loop] = sem
    return sem


def compute_even_scaled_dimensions(
    width: int,
    height: int,
    max_dim: int = MAX_GIF_DIMENSION,
    *,
    fill_longest: bool = False,
) -> tuple[int, int]:
    """Scale (width, height) preserving ratio, rounded to even pixels."""
    if width <= 0 or height <= 0:
        raise MediaValidationError("Invalid video/GIF dimensions.")

    ratio_scale = max_dim / max(width, height)
    scale = ratio_scale if fill_longest else min(1.0, ratio_scale)
    out_w = max(2, (int(round(width * scale)) // 2) * 2)
    out_h = max(2, (int(round(height * scale)) // 2) * 2)
    return out_w, out_h


async def _run_subprocess(
    args: list[str],
    *,
    timeout: float,
    missing_msg: str,
) -> tuple[bytes, bytes]:
    """Run an external binary with timeout and safe process cleanup."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(missing_msg) from exc

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise MediaValidationError(
            "GIF processing timed out. Please try a shorter or smaller file."
        ) from exc

    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace").strip()
        raise MediaValidationError(
            f"Could not process that GIF/MP4 ({err_msg[:180] or 'invalid media'})."
        )
    return stdout, stderr


async def _probe_video_stream(
    input_path: Path,
    *,
    max_duration: float | None = MAX_GIF_DURATION_SECONDS,
) -> tuple[int, int]:
    """Inspect GIF/MP4/WebM dimensions and optionally enforce duration limit."""
    stdout, _ = await _run_subprocess(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,duration",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(input_path),
        ],
        timeout=FFPROBE_TIMEOUT_SECONDS,
        missing_msg="ffprobe is not installed on the server.",
    )
    try:
        payload = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MediaValidationError("Could not read GIF/video metadata.") from exc

    streams = payload.get("streams") or []
    if not streams:
        raise MediaValidationError("Not a supported animation. No video stream found.")

    stream = streams[0]
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise MediaValidationError("Could not determine GIF/video dimensions.")

    if max_duration is not None:
        raw_duration = stream.get("duration") or (payload.get("format") or {}).get("duration")
        if raw_duration is not None and str(raw_duration).upper() != "N/A":
            try:
                duration = float(raw_duration)
            except ValueError:
                duration = 0.0
            if duration > max_duration:
                raise MediaValidationError(
                    f"GIF/MP4 is too long ({int(max_duration)}s max)."
                )

    return width, height


def _render_overlay_png_file(
    overlay_path: Path,
    width: int,
    height: int,
    top_text: str | None,
    bottom_text: str | None,
) -> None:
    overlay = render_text_overlay(width, height, top_text, bottom_text)
    overlay.save(overlay_path, format="PNG")


async def _run_ffmpeg_overlay(
    raw_bytes: bytes,
    raw_text: str,
    *,
    source_ext: str,
    allowed_exts: frozenset[str],
    default_ext: str,
    max_bytes: int,
    max_dim: int,
    fill_longest: bool,
    max_probe_duration: float | None,
    output_ext: str,
    build_encode_args: Callable[[Path, Path, Path, int, int], Awaitable[bytes]],
) -> bytes:
    """Shared bounded-concurrency FFmpeg pipeline for GIFs and video stickers."""
    if not raw_bytes:
        raise MediaValidationError("Empty media file.")
    if len(raw_bytes) > max_bytes:
        raise MediaValidationError(f"File is too large ({max_bytes // (1024 * 1024)} MB max).")

    top_text, bottom_text = parse_meme_text(raw_text)
    safe_ext = source_ext.lower() if source_ext.lower() in allowed_exts else default_ext

    async with _get_gif_semaphore():
        with tempfile.TemporaryDirectory(prefix="memegen_ff_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            input_path = tmp_root / f"input{safe_ext}"
            overlay_path = tmp_root / "overlay.png"
            output_path = tmp_root / f"output{output_ext}"

            input_path.write_bytes(raw_bytes)
            src_w, src_h = await _probe_video_stream(
                input_path,
                max_duration=max_probe_duration,
            )
            out_w, out_h = compute_even_scaled_dimensions(
                src_w,
                src_h,
                max_dim=max_dim,
                fill_longest=fill_longest,
            )

            await asyncio.to_thread(
                _render_overlay_png_file,
                overlay_path,
                out_w,
                out_h,
                top_text,
                bottom_text,
            )

            return await build_encode_args(input_path, overlay_path, output_path, out_w, out_h)
