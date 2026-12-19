from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineQuery,
    InlineQueryResult,
    InlineQueryResultCachedGif,
    InlineQueryResultCachedMpeg4Gif,
    InlineQueryResultCachedPhoto,
    InlineQueryResultCachedSticker,
    InlineQueryResultsButton,
)
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.repositories.memes import list_favorite_memes_by_telegram_id
from memegen.repositories.users import get_user_id_by_telegram_id
from memegen.services.inline_cache import (
    clear_inline_cache,
    get_cached_favorites,
    invalidate_inline_cache,
    set_cached_favorites,
)

logger = logging.getLogger(__name__)

router = Router(name="inline")

INLINE_PAGE_SIZE = 50
INLINE_TELEGRAM_CACHE_TIME = 5

# Learned per-process fallback if Telegram rejects CachedMpeg4Gif for sendAnimation file_ids.
_prefer_cached_gif = False

_KIND_QUERY_ALIASES: dict[str, str] = {
    "image": "image",
    "images": "image",
    "img": "image",
    "photo": "image",
    "photos": "image",
    "gif": "gif",
    "gifs": "gif",
    "mp4": "gif",
    "sticker": "sticker",
    "stickers": "sticker",
}

_RESULT_BUILDERS: dict[str, Callable[[int, str], InlineQueryResult]] = {
    "image": lambda meme_id, file_id: InlineQueryResultCachedPhoto(
        id=str(meme_id),
        photo_file_id=file_id,
    ),
    "gif": lambda meme_id, file_id: InlineQueryResultCachedMpeg4Gif(
        id=str(meme_id),
        mpeg4_file_id=file_id,
    ),
    "sticker": lambda meme_id, file_id: InlineQueryResultCachedSticker(
        id=str(meme_id),
        sticker_file_id=file_id,
    ),
}


def build_inline_result(
    meme_id: int,
    kind: str,
    file_id: str,
    *,
    use_cached_gif: bool | None = None,
) -> InlineQueryResult | None:
    """Map a Meme row into the corresponding cached Telegram inline result."""
    if kind == "gif":
        use_gif = _prefer_cached_gif if use_cached_gif is None else use_cached_gif
        if use_gif:
            return InlineQueryResultCachedGif(
                id=str(meme_id),
                gif_file_id=file_id,
            )
    builder = _RESULT_BUILDERS.get(kind)
    if builder is None:
        logger.warning("Skipping unsupported inline meme kind=%r id=%s", kind, meme_id)
        return None
    return builder(meme_id, file_id)


def _parse_offset(raw_offset: str) -> int:
    if not raw_offset:
        return 0
    try:
        return max(0, int(raw_offset))
    except ValueError:
        return 0


def _build_results_list(
    rows: list[tuple[int, str, str]],
    *,
    use_cached_gif: bool | None = None,
    include_stickers: bool = True,
) -> list[InlineQueryResult]:
    results: list[InlineQueryResult] = []
    for meme_id, kind, file_id in rows:
        if not include_stickers and kind == "sticker":
            continue
        item = build_inline_result(
            meme_id,
            kind,
            file_id,
            use_cached_gif=use_cached_gif,
        )
        if item is not None:
            results.append(item)
    return results


async def _filter_valid_rows(
    inline_query: InlineQuery,
    rows: list[tuple[int, str, str]],
) -> list[tuple[int, str, str]]:
    """Filter out file_ids rejected by the active bot token (e.g. from another bot)."""
    bot = getattr(inline_query, "bot", None)
    get_file = getattr(bot, "get_file", None)
    if bot is None or not callable(get_file):
        return rows

    probe_calls = []
    for _, _, file_id in rows:
        maybe_coro = get_file(file_id)
        if not inspect.isawaitable(maybe_coro):
            return rows
        probe_calls.append(maybe_coro)

    outcomes = await asyncio.gather(*probe_calls, return_exceptions=True)
    valid = [
        row
        for row, outcome in zip(rows, outcomes)
        if not isinstance(outcome, Exception)
    ]
    skipped = len(rows) - len(valid)
    if skipped:
        logger.warning(
            "Filtered out %d inline favorite(s) invalid for the current bot token.",
            skipped,
        )
    return valid


async def _try_non_sticker_fallback(
    inline_query: InlineQuery,
    rows: list[tuple[int, str, str]],
    *,
    next_offset: str,
) -> bool:
    """Retry answering with stickers omitted when mixed/sticker items fail."""
    has_gifs = any(kind == "gif" for _, kind, _ in rows)
    has_stickers = any(kind == "sticker" for _, kind, _ in rows)
    has_non_stickers = any(kind != "sticker" for _, kind, _ in rows)
    if not (has_stickers and has_non_stickers):
        return False

    gif_flags = (_prefer_cached_gif, not _prefer_cached_gif) if has_gifs else (_prefer_cached_gif,)
    for gif_flag in gif_flags:
        non_sticker_results = _build_results_list(
            rows,
            use_cached_gif=gif_flag,
            include_stickers=False,
        )
        if not non_sticker_results:
            continue
        try:
            await inline_query.answer(
                results=non_sticker_results,
                is_personal=True,
                cache_time=INLINE_TELEGRAM_CACHE_TIME,
                next_offset=next_offset,
            )
            return True
        except TelegramBadRequest as exc:
            logger.warning("Inline non-sticker fallback failed (%s).", exc)
    return False


async def _try_answer_variants(
    inline_query: InlineQuery,
    rows: list[tuple[int, str, str]],
    *,
    next_offset: str,
    allow_drop_stickers: bool = True,
) -> bool:
    """Try answering with `rows`, handling GIF class swap and optional sticker fallback."""
    global _prefer_cached_gif

    initial_use_gif = _prefer_cached_gif
    results = _build_results_list(rows, use_cached_gif=initial_use_gif)
    if not results:
        return False

    try:
        await inline_query.answer(
            results=results,
            is_personal=True,
            cache_time=INLINE_TELEGRAM_CACHE_TIME,
            next_offset=next_offset,
        )
        return True
    except TelegramBadRequest as exc:
        logger.warning("Inline answer failed (%s); trying fallback.", exc)

    if any(kind == "gif" for _, kind, _ in rows):
        alt_use_gif = not initial_use_gif
        alt_results = _build_results_list(rows, use_cached_gif=alt_use_gif)
        try:
            await inline_query.answer(
                results=alt_results,
                is_personal=True,
                cache_time=INLINE_TELEGRAM_CACHE_TIME,
                next_offset=next_offset,
            )
            _prefer_cached_gif = alt_use_gif
            logger.info("Switched inline GIF mode to use_cached_gif=%s", alt_use_gif)
            return True
        except TelegramBadRequest as exc2:
            logger.warning("Inline GIF swap fallback failed (%s).", exc2)

    if allow_drop_stickers:
        return await _try_non_sticker_fallback(
            inline_query,
            rows,
            next_offset=next_offset,
        )

    return False


async def _answer_resilient(
    inline_query: InlineQuery,
    rows: list[tuple[int, str, str]],
    *,
    next_offset: str,
    lang: str,
) -> None:
    """Answer inline query, filtering invalid file_ids before dropping stickers."""
    if await _try_answer_variants(
        inline_query,
        rows,
        next_offset=next_offset,
        allow_drop_stickers=False,
    ):
        return

    valid_rows = await _filter_valid_rows(inline_query, rows)
    if valid_rows and len(valid_rows) < len(rows):
        if await _try_answer_variants(
            inline_query,
            valid_rows,
            next_offset=next_offset,
            allow_drop_stickers=True,
        ):
            return
    elif valid_rows:
        if await _try_non_sticker_fallback(
            inline_query,
            valid_rows,
            next_offset=next_offset,
        ):
            return

    await inline_query.answer(
        results=[],
        is_personal=True,
        cache_time=0,
        button=InlineQueryResultsButton(
            text=t("inline.no_favorites", lang),
            start_parameter="make",
        ),
    )


@router.inline_query()
async def on_inline_query(
    inline_query: InlineQuery,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Serve only the querying user's favorite memes, newest first."""
    tg_id = inline_query.from_user.id
    offset = _parse_offset(inline_query.offset)

    if offset == 0:
        cached = get_cached_favorites(tg_id)
        if cached is not None:
            rows, has_more = cached
        else:
            rows, has_more = await list_favorite_memes_by_telegram_id(
                session=session,
                telegram_id=tg_id,
                offset=0,
                limit=INLINE_PAGE_SIZE,
            )
            if not rows:
                user_id = await get_user_id_by_telegram_id(
                    session=session,
                    telegram_id=tg_id,
                )
                if user_id is None:
                    await inline_query.answer(
                        results=[],
                        is_personal=True,
                        cache_time=0,
                        button=InlineQueryResultsButton(
                            text=t("inline.start_bot", lang),
                            start_parameter="inline",
                        ),
                    )
                    return
            set_cached_favorites(tg_id, rows, has_more)
    else:
        rows, has_more = await list_favorite_memes_by_telegram_id(
            session=session,
            telegram_id=tg_id,
            offset=offset,
            limit=INLINE_PAGE_SIZE,
        )

    kind_filter = _KIND_QUERY_ALIASES.get((inline_query.query or "").strip().lower())
    filtered_rows = (
        [row for row in rows if row[1] == kind_filter]
        if kind_filter is not None
        else rows
    )

    if not filtered_rows and offset == 0:
        await inline_query.answer(
            results=[],
            is_personal=True,
            cache_time=0,
            button=InlineQueryResultsButton(
                text=t("inline.no_favorites", lang),
                start_parameter="make",
            ),
        )
        return

    next_offset = str(offset + INLINE_PAGE_SIZE) if has_more else ""
    await _answer_resilient(
        inline_query,
        filtered_rows,
        next_offset=next_offset,
        lang=lang,
    )


def reset_inline_gif_preference() -> None:
    """Reset learned GIF result class flag (used in tests)."""
    global _prefer_cached_gif
    _prefer_cached_gif = False


__all__ = [
    "INLINE_PAGE_SIZE",
    "INLINE_TELEGRAM_CACHE_TIME",
    "build_inline_result",
    "clear_inline_cache",
    "invalidate_inline_cache",
    "on_inline_query",
    "reset_inline_gif_preference",
    "router",
]
