from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from memegen.services.media.text import FONT_PATH, render_text_overlay

MAX_IMAGE_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP decompression-bomb guard
MAX_IMAGE_DIMENSION = 1280
JPEG_QUALITY = 85
MAX_MEME_TEXT_LENGTH = 200

SUPPORTED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp"})
SUPPORTED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
_SUPPORTED_PILLOW_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


class MediaValidationError(ValueError):
    """Raised when uploaded media or text fails validation or decoding."""


def _matches_supported_document(
    mime_type: str | None,
    file_name: str | None,
    allowed_mimes: frozenset[str],
    allowed_exts: frozenset[str],
) -> bool:
    normalized_mime = (mime_type or "").strip().lower()
    if normalized_mime in allowed_mimes:
        return True
    if normalized_mime and normalized_mime != "application/octet-stream":
        return False
    suffix = Path(file_name or "").suffix.lower()
    return suffix in allowed_exts


def is_supported_image_document(
    mime_type: str | None,
    file_name: str | None,
) -> bool:
    """Return True if a Telegram document represents a JPG, PNG, or WebP image."""
    return _matches_supported_document(
        mime_type,
        file_name,
        SUPPORTED_IMAGE_MIME_TYPES,
        SUPPORTED_IMAGE_EXTENSIONS,
    )


def parse_meme_text(raw_text: str) -> tuple[str | None, str | None]:
    """Parse user text into (top_text, bottom_text).

    Default is top text only. Using '|' splits into top and bottom text.
    """
    cleaned = raw_text.strip()
    if not cleaned:
        raise MediaValidationError("Text cannot be empty. Please send the text for your meme.")
    if len(cleaned) > MAX_MEME_TEXT_LENGTH:
        raise MediaValidationError(
            f"Text is too long ({len(cleaned)}/{MAX_MEME_TEXT_LENGTH} characters max)."
        )

    if "|" in cleaned:
        raw_top, raw_bottom = cleaned.split("|", 1)
        top_text = raw_top.strip() or None
        bottom_text = raw_bottom.strip() or None
    else:
        top_text = cleaned
        bottom_text = None

    if top_text is None and bottom_text is None:
        raise MediaValidationError("Text cannot be empty. Please send the text for your meme.")

    return top_text, bottom_text


def _decode_rgba_image(
    raw_bytes: bytes,
    *,
    allowed_formats: frozenset[str],
    max_bytes: int,
    label: str,
    unsupported_msg: str,
) -> Image.Image:
    """Safely validate and decode raw bytes into an EXIF-corrected RGBA Image."""
    if not raw_bytes:
        raise MediaValidationError(f"Empty {label} file.")
    if len(raw_bytes) > max_bytes:
        raise MediaValidationError(
            f"{label.capitalize()} is too large ({max_bytes // (1024 * 1024)} MB max)."
        )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        try:
            with Image.open(BytesIO(raw_bytes)) as opened:
                if opened.format not in allowed_formats:
                    raise MediaValidationError(unsupported_msg)
                if opened.width * opened.height > MAX_IMAGE_PIXELS:
                    raise MediaValidationError(f"{label.capitalize()} resolution is too large.")
                transposed = ImageOps.exif_transpose(opened)
                return transposed.convert("RGBA")
        except Image.DecompressionBombError as exc:
            raise MediaValidationError(f"{label.capitalize()} resolution is too large.") from exc
        except (UnidentifiedImageError, OSError) as exc:
            raise MediaValidationError(f"Could not read that {label}.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit


__all__ = [
    "FONT_PATH",
    "JPEG_QUALITY",
    "MAX_IMAGE_DIMENSION",
    "MAX_IMAGE_FILE_BYTES",
    "MAX_IMAGE_PIXELS",
    "MAX_MEME_TEXT_LENGTH",
    "MediaValidationError",
    "SUPPORTED_IMAGE_EXTENSIONS",
    "SUPPORTED_IMAGE_MIME_TYPES",
    "_SUPPORTED_PILLOW_FORMATS",
    "_decode_rgba_image",
    "_matches_supported_document",
    "is_supported_image_document",
    "parse_meme_text",
    "render_text_overlay",
]
