from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

FONT_PATH = (
    Path(__file__).resolve().parent.parent.parent / "assets" / "fonts" / "DejaVuSans-Bold.ttf"
)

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


def _load_font(size: int) -> ImageFont.FreeTypeFont:
    if not FONT_PATH.exists():
        raise RuntimeError(f"Bundled meme font not found at {FONT_PATH}")
    return ImageFont.truetype(str(FONT_PATH), size=size)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    """Wrap text into lines that fit within max_width pixels."""
    lines: list[str] = []
    for paragraph in text.splitlines():
        words = paragraph.split()
        if not words:
            continue
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip() if current else word
            if draw.textlength(candidate, font=font) <= max_width:
                current = candidate
                continue

            if current:
                lines.append(current)
                current = ""

            if draw.textlength(word, font=font) <= max_width:
                current = word
            else:
                # Break an oversized single word so it stays inside the frame.
                chunk = ""
                for ch in word:
                    test_chunk = chunk + ch
                    if draw.textlength(test_chunk, font=font) <= max_width or not chunk:
                        chunk = test_chunk
                    else:
                        lines.append(chunk)
                        chunk = ch
                current = chunk
        if current:
            lines.append(current)
    return lines or [text]


def _fit_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_height: int,
    initial_size: int,
    min_size: int = 12,
) -> tuple[ImageFont.FreeTypeFont, list[str], int, int]:
    """Choose the largest font size (down to min_size) that fits within bounds."""
    size = max(min_size, initial_size)
    while size >= min_size:
        font = _load_font(size)
        lines = _wrap_text(draw, text, font, max_width)
        stroke_width = max(2, size // 12)
        spacing = max(4, size // 5)
        joined = "\n".join(lines)
        bbox = draw.multiline_textbbox(
            (0, 0),
            joined,
            font=font,
            spacing=spacing,
            stroke_width=stroke_width,
            align="center",
        )
        block_w = bbox[2] - bbox[0]
        block_h = bbox[3] - bbox[1]
        if block_w <= max_width and block_h <= max_height:
            return font, lines, spacing, stroke_width
        step = 3 if size > 36 else 2
        size -= step

    font = _load_font(min_size)
    lines = _wrap_text(draw, text, font, max_width)
    return font, lines, max(4, min_size // 5), max(2, min_size // 12)


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    width: int,
    height: int,
    *,
    is_top: bool,
) -> None:
    """Fit and draw either the top or bottom meme text block onto draw."""
    max_width = max(1, int(width * 0.90))
    max_block_height = max(1, int(height * 0.36))
    margin_y = max(8, int(height * 0.04))
    initial_size = max(16, min(int(width * 0.12), int(height * 0.10)))

    font, lines, spacing, stroke = _fit_text_block(
        draw, text, max_width, max_block_height, initial_size
    )
    joined = "\n".join(lines)
    bbox = draw.multiline_textbbox(
        (0, 0),
        joined,
        font=font,
        spacing=spacing,
        stroke_width=stroke,
        align="center",
    )
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    x = (width - text_w) / 2 - bbox[0]
    y = (margin_y - bbox[1]) if is_top else (height - margin_y - text_h - bbox[1])

    draw.multiline_text(
        (x, y),
        joined,
        font=font,
        fill=(255, 255, 255, 255),
        stroke_width=stroke,
        stroke_fill=(0, 0, 0, 255),
        spacing=spacing,
        align="center",
    )


def render_text_overlay(
    width: int,
    height: int,
    top_text: str | None = None,
    bottom_text: str | None = None,
) -> Image.Image:
    """Render meme text onto a transparent RGBA image matching (width, height)."""
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if top_text:
        _draw_text_block(draw, top_text, width, height, is_top=True)
    if bottom_text:
        _draw_text_block(draw, bottom_text, width, height, is_top=False)

    return overlay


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
