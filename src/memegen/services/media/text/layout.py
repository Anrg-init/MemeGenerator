from __future__ import annotations

from dataclasses import dataclass

from PIL import ImageDraw

from memegen.services.media.text.emoji import (
    get_emoji_sprite,
    match_emoji_at,
    measure_emoji,
)
from memegen.services.media.text.fonts import (
    ScriptKind,
    TextRun,
    is_japanese_char,
    load_font,
    split_text_runs,
)


@dataclass(frozen=True, slots=True)
class MeasuredLine:
    """Wrapped line together with its pre-split script runs and typographic bounds."""

    text: str
    runs: tuple[TextRun, ...]
    advance_width: float
    visual_width: float
    ascent: int
    descent: int

    @property
    def height(self) -> int:
        return self.ascent + self.descent


def _tokenize_paragraph(paragraph: str) -> list[str]:
    """Break a paragraph into wrappable tokens (spaces, emojis, JP chars, words)."""
    tokens: list[str] = []
    pos = 0
    length = len(paragraph)

    while pos < length:
        if paragraph[pos].isspace():
            while pos < length and paragraph[pos].isspace():
                pos += 1
            if tokens and tokens[-1] != " ":
                tokens.append(" ")
            continue

        emoji_end = match_emoji_at(paragraph, pos)
        if emoji_end > pos:
            cluster = paragraph[pos:emoji_end]
            if get_emoji_sprite(cluster, 24) is not None:
                tokens.append(cluster)
                pos = emoji_end
                continue

        ch = paragraph[pos]
        if is_japanese_char(ch):
            tokens.append(ch)
            pos += 1
            continue

        start = pos
        while pos < length:
            if paragraph[pos].isspace() or is_japanese_char(paragraph[pos]):
                break
            next_emoji = match_emoji_at(paragraph, pos)
            if next_emoji > pos and get_emoji_sprite(paragraph[pos:next_emoji], 24) is not None:
                break
            pos += 1
        tokens.append(paragraph[start:pos])

    if tokens and tokens[-1] == " ":
        tokens.pop()
    return tokens


def _measure_runs_width(
    draw: ImageDraw.ImageDraw,
    runs: list[TextRun],
    font_size: int,
    stroke_width: int,
) -> float:
    advance = 0.0
    for run in runs:
        if run.script == ScriptKind.EMOJI:
            dims = measure_emoji(run.text, font_size, stroke_width)
            if dims is not None:
                advance += dims[0]
                continue
        font = load_font(run.script, font_size)
        advance += draw.textlength(run.text, font=font)
    return advance


def measure_line(
    draw: ImageDraw.ImageDraw,
    line_text: str,
    font_size: int,
    stroke_width: int,
) -> MeasuredLine:
    """Measure horizontal width and baseline-relative ascent/descent for one line."""
    runs = split_text_runs(line_text)
    advance = 0.0
    default_ascent, default_descent = load_font(ScriptKind.DEFAULT, font_size).getmetrics()
    max_ascent = default_ascent
    max_descent = default_descent

    for run in runs:
        if run.script == ScriptKind.EMOJI:
            dims = measure_emoji(run.text, font_size, stroke_width)
            if dims is not None:
                ew, eh = dims
                advance += ew
                max_ascent = max(max_ascent, round(eh * 0.85))
                max_descent = max(max_descent, round(eh * 0.15))
                continue

        font = load_font(run.script, font_size)
        advance += draw.textlength(run.text, font=font)
        ascent, descent = font.getmetrics()
        max_ascent = max(max_ascent, ascent)
        max_descent = max(max_descent, descent)
        try:
            bbox = draw.textbbox(
                (0, 0),
                run.text,
                font=font,
                stroke_width=stroke_width,
                anchor="ls",
            )
            max_ascent = max(max_ascent, -int(bbox[1]))
            max_descent = max(max_descent, int(bbox[3]))
        except Exception:
            pass

    return MeasuredLine(
        text=line_text,
        runs=tuple(runs),
        advance_width=advance,
        visual_width=advance + stroke_width * 2,
        ascent=max_ascent,
        descent=max_descent,
    )


def _line_fits_width(
    draw: ImageDraw.ImageDraw,
    candidate: str,
    font_size: int,
    stroke_width: int,
    max_width: int,
) -> bool:
    runs = split_text_runs(candidate)
    advance = _measure_runs_width(draw, runs, font_size, stroke_width)
    return (advance + stroke_width * 2) <= max_width


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_size: int,
    stroke_width: int,
    max_width: int,
) -> list[str]:
    """Wrap `text` into lines fitting within `max_width` across scripts and emojis."""
    lines: list[str] = []
    for paragraph in text.splitlines():
        tokens = _tokenize_paragraph(paragraph)
        if not tokens:
            continue

        current = ""
        pending_space = ""
        for token in tokens:
            if token == " ":
                if current:
                    pending_space = " "
                continue

            candidate = f"{current}{pending_space}{token}" if current else token
            if _line_fits_width(draw, candidate, font_size, stroke_width, max_width):
                current = candidate
                pending_space = ""
                continue

            if current:
                lines.append(current)
                current = ""
                pending_space = ""

            if _line_fits_width(draw, token, font_size, stroke_width, max_width):
                current = token
                continue

            # Break an oversized single word so it stays inside the frame.
            chunk = ""
            for ch in token:
                test_chunk = chunk + ch
                if not chunk or _line_fits_width(
                    draw, test_chunk, font_size, stroke_width, max_width
                ):
                    chunk = test_chunk
                else:
                    lines.append(chunk)
                    chunk = ch
            current = chunk

        if current:
            lines.append(current)

    return lines or [text]


def fit_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_height: int,
    initial_size: int,
    min_size: int = 12,
) -> tuple[int, list[MeasuredLine], int, int]:
    """Choose the largest font size (down to `min_size`) fitting `(max_width, max_height)`."""
    size = max(min_size, initial_size)
    while size >= min_size:
        stroke_width = max(2, size // 12)
        spacing = max(4, size // 5)
        raw_lines = wrap_text(draw, text, size, stroke_width, max_width)
        measured = [measure_line(draw, line, size, stroke_width) for line in raw_lines]
        block_w = max((line.visual_width for line in measured), default=0.0)
        block_h = sum(line.height for line in measured) + spacing * max(0, len(measured) - 1)
        if block_w <= max_width and block_h <= max_height:
            return size, measured, spacing, stroke_width
        step = 3 if size > 36 else 2
        size -= step

    stroke_width = max(2, min_size // 12)
    spacing = max(4, min_size // 5)
    raw_lines = wrap_text(draw, text, min_size, stroke_width, max_width)
    measured = [measure_line(draw, line, min_size, stroke_width) for line in raw_lines]
    return min_size, measured, spacing, stroke_width
