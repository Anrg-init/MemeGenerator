from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from memegen.services.media.text.emoji import get_emoji_sprite, match_emoji_at

_FONTS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "assets" / "fonts"

FONT_PATH = _FONTS_DIR / "DejaVuSans-Bold.ttf"
DEVANAGARI_FONT_PATH = _FONTS_DIR / "NotoSansDevanagari-Bold.ttf"
JAPANESE_FONT_PATH = _FONTS_DIR / "NotoSansCJK-Bold.ttc"
JAPANESE_TTC_INDEX = 0  # Index 0 in NotoSansCJK-Bold.ttc is Noto Sans CJK JP Bold.

_ZWNJ = "\u200c"
_ZWJ = "\u200d"


class ScriptKind(StrEnum):
    """Font script categories used to render multilingual meme text."""

    DEFAULT = "default"
    DEVANAGARI = "devanagari"
    JAPANESE = "japanese"
    EMOJI = "emoji"


@dataclass(frozen=True, slots=True)
class TextRun:
    """Contiguous piece of text rendered using a single font or emoji sprite."""

    script: ScriptKind
    text: str


def is_devanagari_char(ch: str) -> bool:
    """Return True for Devanagari (Hindi) Unicode codepoints."""
    cp = ord(ch)
    return (
        0x0900 <= cp <= 0x097F
        or 0x1CD0 <= cp <= 0x1CFF
        or 0xA8E0 <= cp <= 0xA8FF
    )


def is_japanese_char(ch: str) -> bool:
    """Return True for Hiragana, Katakana, Kanji/CJK, and Japanese punctuation."""
    cp = ord(ch)
    return (
        0x3000 <= cp <= 0x303F  # CJK symbols & punctuation (including 、 。 「 」)
        or 0x3040 <= cp <= 0x309F  # Hiragana
        or 0x30A0 <= cp <= 0x30FF  # Katakana
        or 0x31F0 <= cp <= 0x31FF  # Katakana Phonetic Extensions
        or 0x3400 <= cp <= 0x4DBF  # CJK Unified Ideographs Extension A
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs (Kanji)
        or 0xF900 <= cp <= 0xFAFF  # CJK Compatibility Ideographs
        or 0xFF01 <= cp <= 0xFF60  # Fullwidth ASCII & punctuation (e.g. ！ ？)
        or 0xFF65 <= cp <= 0xFF9F  # Halfwidth Katakana
    )


def classify_char_script(ch: str) -> ScriptKind:
    """Return the non-emoji script font required for a single character."""
    if is_devanagari_char(ch):
        return ScriptKind.DEVANAGARI
    if is_japanese_char(ch):
        return ScriptKind.JAPANESE
    return ScriptKind.DEFAULT


@lru_cache(maxsize=256)
def load_font(script: ScriptKind, size: int) -> ImageFont.FreeTypeFont:
    """Load and cache a FreeType font for the given script and pixel size."""
    if script == ScriptKind.DEVANAGARI and DEVANAGARI_FONT_PATH.exists():
        return ImageFont.truetype(str(DEVANAGARI_FONT_PATH), size=size)
    if script == ScriptKind.JAPANESE and JAPANESE_FONT_PATH.exists():
        return ImageFont.truetype(
            str(JAPANESE_FONT_PATH),
            size=size,
            index=JAPANESE_TTC_INDEX,
        )

    if not FONT_PATH.exists():
        raise RuntimeError(f"Bundled meme font not found at {FONT_PATH}")
    return ImageFont.truetype(str(FONT_PATH), size=size)


def split_text_runs(text: str) -> list[TextRun]:
    """Split `text` into contiguous runs by script (Default, Hindi, Japanese, Emoji)."""
    if not text:
        return []

    runs: list[TextRun] = []
    pos = 0
    length = len(text)
    current_script: ScriptKind | None = None
    buf: list[str] = []

    def _flush() -> None:
        nonlocal current_script
        if buf and current_script is not None:
            runs.append(TextRun(current_script, "".join(buf)))
            buf.clear()
        current_script = None

    while pos < length:
        emoji_end = match_emoji_at(text, pos)
        if emoji_end > pos:
            cluster = text[pos:emoji_end]
            # Only treat as EMOJI run if NotoColorEmoji can render this cluster;
            # otherwise fall back cleanly to normal font text.
            if get_emoji_sprite(cluster, 24) is not None:
                _flush()
                runs.append(TextRun(ScriptKind.EMOJI, cluster))
                pos = emoji_end
                continue

        ch = text[pos]
        # Keep ZWNJ/ZWJ attached to the surrounding script so shaping stays intact.
        if ch in (_ZWNJ, _ZWJ) and current_script is not None:
            buf.append(ch)
            pos += 1
            continue

        script = classify_char_script(ch)
        if current_script is None:
            current_script = script
        elif script != current_script:
            _flush()
            current_script = script

        buf.append(ch)
        pos += 1

    _flush()
    return runs
