from __future__ import annotations

from PIL import Image, ImageDraw

from memegen.services.media.text.emoji import (
    emoji_padding,
    emoji_target_height,
    get_emoji_sprite,
)
from memegen.services.media.text.fonts import ScriptKind, load_font
from memegen.services.media.text.layout import fit_text_block


def _draw_text_block(
    overlay: Image.Image,
    draw: ImageDraw.ImageDraw,
    text: str,
    width: int,
    height: int,
    *,
    is_top: bool,
) -> None:
    """Fit and draw a top or bottom meme text block (multilingual + color emoji)."""
    max_width = max(1, int(width * 0.90))
    max_block_height = max(1, int(height * 0.36))
    margin_y = max(8, int(height * 0.04))
    initial_size = max(16, min(int(width * 0.12), int(height * 0.10)))

    font_size, lines, spacing, stroke = fit_text_block(
        draw, text, max_width, max_block_height, initial_size
    )
    total_block_h = sum(line.height for line in lines) + spacing * max(0, len(lines) - 1)
    y_cursor = margin_y if is_top else max(margin_y, height - margin_y - total_block_h)

    emoji_h = emoji_target_height(font_size)
    emoji_pad = emoji_padding(font_size, stroke)

    for line in lines:
        baseline_y = y_cursor + line.ascent
        pen_x = (width - line.advance_width) / 2.0

        for run in line.runs:
            if run.script == ScriptKind.EMOJI:
                sprite = get_emoji_sprite(run.text, emoji_h)
                if sprite is not None:
                    paste_x = max(0, round(pen_x + emoji_pad))
                    paste_y = max(0, round(baseline_y - sprite.height * 0.85))
                    if paste_x < width and paste_y < height:
                        overlay.alpha_composite(sprite, (paste_x, paste_y))
                    pen_x += sprite.width + emoji_pad * 2
                    continue

            font = load_font(run.script, font_size)
            draw.text(
                (pen_x, baseline_y),
                run.text,
                font=font,
                fill=(255, 255, 255, 255),
                stroke_width=stroke,
                stroke_fill=(0, 0, 0, 255),
                anchor="ls",
            )
            pen_x += draw.textlength(run.text, font=font)

        y_cursor += line.height + spacing


def render_text_overlay(
    width: int,
    height: int,
    top_text: str | None = None,
    bottom_text: str | None = None,
) -> Image.Image:
    """Render meme text onto a transparent RGBA image matching `(width, height)`."""
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if top_text:
        _draw_text_block(overlay, draw, top_text, width, height, is_top=True)
    if bottom_text:
        _draw_text_block(overlay, draw, bottom_text, width, height, is_top=False)

    return overlay
