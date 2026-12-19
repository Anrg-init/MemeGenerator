from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

EMOJI_FONT_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent / "assets" / "fonts" / "NotoColorEmoji.ttf"
)
# NotoColorEmoji is a CBDT/CBLC bitmap font whose native strike size is 109px.
EMOJI_STRIKE_SIZE = 109

_VARIATION_SELECTOR_16 = 0xFE0F
_VARIATION_SELECTOR_15 = 0xFE0E
_COMBINING_ENCLOSING_KEYCAP = 0x20E3
_ZERO_WIDTH_JOINER = 0x200D
_TAG_START = 0xE0020
_TAG_END = 0xE007E
_TAG_CANCEL = 0xE007F

_EXPLICIT_EMOJI_CODEPOINTS = frozenset(
    {
        0x203C,
        0x2049,
        0x231A,
        0x231B,
        0x2328,
        0x23CF,
        0x24C2,
        0x25AA,
        0x25AB,
        0x25B6,
        0x25C0,
        0x2934,
        0x2935,
        0x3030,
        0x303D,
        0x3297,
        0x3299,
    }
)
_VS16_ONLY_EMOJI_CODEPOINTS = frozenset({0x00A9, 0x00AE, 0x2122, 0x2139})


def _is_regional_indicator(cp: int) -> bool:
    return 0x1F1E6 <= cp <= 0x1F1FF


def _is_skin_tone_modifier(cp: int) -> bool:
    return 0x1F3FB <= cp <= 0x1F3FF


def _is_keycap_base(cp: int) -> bool:
    return cp in {0x23, 0x2A} or (0x30 <= cp <= 0x39)


def _is_emoji_base(cp: int) -> bool:
    if _is_skin_tone_modifier(cp):
        return False
    return (
        0x1F300 <= cp <= 0x1FAFF
        or 0x1F004 <= cp <= 0x1F0CF
        or 0x1F170 <= cp <= 0x1F19A
        or 0x2600 <= cp <= 0x27BF
        or 0x23E9 <= cp <= 0x23FA
        or 0x25FB <= cp <= 0x25FE
        or 0x2B05 <= cp <= 0x2B55
        or 0x2194 <= cp <= 0x21AA
        or cp in _EXPLICIT_EMOJI_CODEPOINTS
    )


def _consume_emoji_modifiers(text: str, end: int) -> int:
    length = len(text)
    if end < length and ord(text[end]) == _VARIATION_SELECTOR_16:
        end += 1
    if end < length and _is_skin_tone_modifier(ord(text[end])):
        end += 1
    if end < length and ord(text[end]) == _VARIATION_SELECTOR_16:
        end += 1
    return end


def match_emoji_at(text: str, pos: int) -> int:
    """Return the end index if `text[pos:]` starts with an emoji cluster, else 0."""
    length = len(text)
    if pos >= length:
        return 0

    cp = ord(text[pos])

    # Keycap sequences: [0-9#*], optional U+FE0F, and U+20E3.
    if _is_keycap_base(cp):
        idx = pos + 1
        if idx < length and ord(text[idx]) == _VARIATION_SELECTOR_16:
            idx += 1
        if idx < length and ord(text[idx]) == _COMBINING_ENCLOSING_KEYCAP:
            return idx + 1
        return 0

    # Symbols like © / ® / ™ are treated as emoji only when explicitly paired with VS16.
    if cp in _VS16_ONLY_EMOJI_CODEPOINTS:
        if pos + 1 < length and ord(text[pos + 1]) == _VARIATION_SELECTOR_16:
            return pos + 2
        return 0

    # Flag pairs: two consecutive regional indicator codepoints.
    if _is_regional_indicator(cp):
        if pos + 1 < length and _is_regional_indicator(ord(text[pos + 1])):
            return pos + 2
        return pos + 1

    if not _is_emoji_base(cp):
        return 0

    # Respect text presentation selector (U+FE0E) by keeping it as text.
    if pos + 1 < length and ord(text[pos + 1]) == _VARIATION_SELECTOR_15:
        return 0

    end = _consume_emoji_modifiers(text, pos + 1)

    # Subdivision tag sequence (e.g., England/Scotland/Wales flags).
    if cp == 0x1F3F4 and end < length and _TAG_START <= ord(text[end]) <= _TAG_END:
        while end < length and _TAG_START <= ord(text[end]) <= _TAG_END:
            end += 1
        if end < length and ord(text[end]) == _TAG_CANCEL:
            end += 1
        return end

    # ZWJ sequences (e.g., family, heart on fire, professions).
    while end + 1 < length and ord(text[end]) == _ZERO_WIDTH_JOINER:
        next_cp = ord(text[end + 1])
        if not (_is_emoji_base(next_cp) or _is_regional_indicator(next_cp)):
            break
        end = _consume_emoji_modifiers(text, end + 2)

    return end


@lru_cache(maxsize=1)
def _load_emoji_font() -> ImageFont.FreeTypeFont | None:
    if not EMOJI_FONT_PATH.exists():
        return None
    return ImageFont.truetype(str(EMOJI_FONT_PATH), size=EMOJI_STRIKE_SIZE)


@lru_cache(maxsize=256)
def _render_emoji_native(cluster: str) -> Image.Image | None:
    """Render a single emoji cluster at NotoColorEmoji's native 109px strike."""
    font = _load_emoji_font()
    if font is None:
        return None

    # Generous padding avoids clipping wide flags or ZWJ glyphs.
    tile = Image.new("RGBA", (320, 220), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    try:
        draw.text((40, 40), cluster, font=font, embedded_color=True)
    except Exception:
        return None

    bbox = tile.getbbox()
    if bbox is None:
        return None
    return tile.crop(bbox)


@lru_cache(maxsize=512)
def get_emoji_sprite(cluster: str, target_height: int) -> Image.Image | None:
    """Return a cached RGBA emoji image scaled cleanly to `target_height`."""
    if target_height <= 0:
        return None
    native = _render_emoji_native(cluster)
    if native is None:
        return None

    target_width = max(1, round(native.width * (target_height / native.height)))
    if native.height == target_height and native.width == target_width:
        return native
    return native.resize((target_width, target_height), Image.Resampling.LANCZOS)


def emoji_target_height(font_size: int) -> int:
    """Compute balanced visual emoji height for a given meme text `font_size`."""
    return max(10, round(font_size * 1.05))


def emoji_padding(font_size: int, stroke_width: int) -> int:
    """Return slight horizontal breathing room around inline emoji sprites."""
    return max(2, stroke_width, round(font_size * 0.06))


def measure_emoji(cluster: str, font_size: int, stroke_width: int) -> tuple[int, int] | None:
    """Return `(advance_width, sprite_height)` for an emoji, or None if unavailable."""
    target_h = emoji_target_height(font_size)
    sprite = get_emoji_sprite(cluster, target_h)
    if sprite is None:
        return None
    pad = emoji_padding(font_size, stroke_width)
    return sprite.width + pad * 2, sprite.height
