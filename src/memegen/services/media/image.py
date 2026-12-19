from __future__ import annotations

import asyncio
from io import BytesIO

from PIL import Image

from memegen.services.media.common import (
    _SUPPORTED_PILLOW_FORMATS,
    JPEG_QUALITY,
    MAX_IMAGE_DIMENSION,
    MAX_IMAGE_FILE_BYTES,
    _decode_rgba_image,
    parse_meme_text,
    render_text_overlay,
)


def render_image_meme(
    image_bytes: bytes,
    top_text: str | None = None,
    bottom_text: str | None = None,
) -> bytes:
    """Decode an image, preserve aspect ratio (max 1280px), draw text, and encode JPEG."""
    rgba = _decode_rgba_image(
        image_bytes,
        allowed_formats=_SUPPORTED_PILLOW_FORMATS,
        max_bytes=MAX_IMAGE_FILE_BYTES,
        label="image",
        unsupported_msg="Not a supported image. Please send a photo, or a JPG, PNG, or WebP file.",
    )

    if max(rgba.width, rgba.height) > MAX_IMAGE_DIMENSION:
        rgba.thumbnail(
            (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
            Image.Resampling.LANCZOS,
        )

    overlay = render_text_overlay(rgba.width, rgba.height, top_text, bottom_text)
    composited = Image.alpha_composite(rgba, overlay)

    # Flatten transparency onto white before saving as JPEG.
    background = Image.new("RGB", composited.size, (255, 255, 255))
    background.paste(composited, mask=composited.getchannel("A"))

    output = BytesIO()
    background.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return output.getvalue()


async def create_image_meme(image_bytes: bytes, raw_text: str) -> bytes:
    """Validate text and render an image meme off the event loop."""
    top_text, bottom_text = parse_meme_text(raw_text)
    return await asyncio.to_thread(render_image_meme, image_bytes, top_text, bottom_text)
