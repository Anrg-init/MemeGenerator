from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from memegen.services.media import create_image_meme, render_text_overlay
from memegen.services.media.text import (
    DEVANAGARI_FONT_PATH,
    EMOJI_FONT_PATH,
    FONT_PATH,
    JAPANESE_FONT_PATH,
    ScriptKind,
    TextRun,
    match_emoji_at,
    split_text_runs,
)
from memegen.services.media.text.layout import wrap_text


def test_bundled_fonts_exist() -> None:
    assert FONT_PATH.exists()
    assert DEVANAGARI_FONT_PATH.exists()
    assert JAPANESE_FONT_PATH.exists()
    assert EMOJI_FONT_PATH.exists()


@pytest.mark.parametrize(
    ("sample", "expected_len"),
    [
        ("😂", 1),
        ("👍🏽", 2),
        ("🇮🇳", 2),
        ("🇯🇵", 2),
        ("2️⃣", 3),
        ("👨‍👩‍👧", 5),
        ("❤️‍🔥", 4),
    ],
)
def test_match_emoji_at_handles_complex_clusters(sample: str, expected_len: int) -> None:
    assert match_emoji_at(sample, 0) == expected_len
    assert match_emoji_at("abc", 0) == 0
    assert match_emoji_at("123", 0) == 0


def test_split_text_runs_separates_hindi_japanese_emojis_and_default() -> None:
    runs = split_text_runs("Bhai नमस्ते 東京 😂🇮🇳")
    assert runs == [
        TextRun(ScriptKind.DEFAULT, "Bhai "),
        TextRun(ScriptKind.DEVANAGARI, "नमस्ते"),
        TextRun(ScriptKind.DEFAULT, " "),
        TextRun(ScriptKind.JAPANESE, "東京"),
        TextRun(ScriptKind.DEFAULT, " "),
        TextRun(ScriptKind.EMOJI, "😂"),
        TextRun(ScriptKind.EMOJI, "🇮🇳"),
    ]


def test_split_text_runs_preserves_zwj_inside_devanagari_and_persian() -> None:
    persian = "می\u200cخواهم"
    assert split_text_runs(persian) == [TextRun(ScriptKind.DEFAULT, persian)]

    hindi_zwj = "क\u200dष"
    assert split_text_runs(hindi_zwj) == [TextRun(ScriptKind.DEVANAGARI, hindi_zwj)]


def test_wrap_text_wraps_unspaced_japanese_within_max_width() -> None:
    img = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    jp = "こんにちは東京タワーで日本語のテストをしています"
    lines = wrap_text(draw, jp, font_size=32, stroke_width=2, max_width=260)
    assert len(lines) >= 2
    assert "".join(lines) == jp


@pytest.mark.parametrize(
    "text",
    [
        "नमस्ते भाई! क्या हाल है?",
        "こんにちは 東京 ミーム",
        "Bhai 😂 नमस्ते 東京 🔥",
        "שלום שלום | سلام دنیا",
        "Привет Қалай 🇮🇳 🇯🇵 👍🏽 👨‍👩‍👧",
    ],
)
def test_render_text_overlay_renders_multilingual_and_tiny_canvases(text: str) -> None:
    top, _, bottom = text.partition("|")
    overlay = render_text_overlay(720, 480, top.strip(), bottom.strip() or None)
    assert overlay.size == (720, 480)
    assert overlay.getbbox() is not None

    tiny = render_text_overlay(64, 64, top.strip(), None)
    assert tiny.size == (64, 64)
    assert tiny.getbbox() is not None


def test_render_text_overlay_draws_full_color_emojis() -> None:
    overlay = render_text_overlay(400, 240, "😂🔥❤️🇮🇳", None)
    colored_pixels = [
        (r, g, b)
        for r, g, b, a in overlay.get_flattened_data()
        if a > 200 and max(abs(r - g), abs(g - b), abs(r - b)) > 30
    ]
    assert len(colored_pixels) > 200


async def test_create_image_meme_with_hindi_japanese_and_emoji() -> None:
    base = Image.new("RGB", (600, 400), (60, 70, 90))
    buf = BytesIO()
    base.save(buf, format="PNG")

    out = await create_image_meme(buf.getvalue(), "नमस्ते भाई 😂 | 東京 🇯🇵 🔥")
    with Image.open(BytesIO(out)) as result:
        assert result.format == "JPEG"
        assert result.size == (600, 400)
