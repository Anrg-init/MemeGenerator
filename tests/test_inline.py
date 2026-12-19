from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineQueryResultCachedGif,
    InlineQueryResultCachedMpeg4Gif,
    InlineQueryResultCachedPhoto,
    InlineQueryResultCachedSticker,
)

from memegen.handlers.inline import (
    INLINE_PAGE_SIZE,
    INLINE_TELEGRAM_CACHE_TIME,
    clear_inline_cache,
    invalidate_inline_cache,
    on_inline_query,
    reset_inline_gif_preference,
)


@pytest.fixture(autouse=True)
def _reset_inline_cache():
    clear_inline_cache()
    reset_inline_gif_preference()
    yield
    clear_inline_cache()
    reset_inline_gif_preference()


def _make_inline_query(tg_id: int = 1001, offset: str = "", query: str = "") -> MagicMock:
    iq = MagicMock()
    iq.from_user = SimpleNamespace(id=tg_id)
    iq.offset = offset
    iq.query = query
    iq.answer = AsyncMock()
    return iq


async def test_inline_query_unregistered_user_shows_start_button() -> None:
    iq = _make_inline_query(tg_id=99999)
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
            new_callable=AsyncMock,
            return_value=([], False),
        ),
        patch(
            "memegen.handlers.inline.get_user_id_by_telegram_id",
            new_callable=AsyncMock,
            return_value=None,
        ) as mock_lookup,
    ):
        await on_inline_query(iq, session)

    mock_lookup.assert_awaited_once_with(session=session, telegram_id=99999)
    iq.answer.assert_awaited_once()
    kwargs = iq.answer.call_args.kwargs
    assert kwargs["results"] == []
    assert kwargs["is_personal"] is True
    assert kwargs["cache_time"] == 0
    assert kwargs["button"].text == "Start the bot"
    assert kwargs["button"].start_parameter == "inline"


async def test_inline_query_registered_with_no_favorites_shows_prompt_button() -> None:
    iq = _make_inline_query(tg_id=1001, offset="")
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
            new_callable=AsyncMock,
            return_value=([], False),
        ),
        patch(
            "memegen.handlers.inline.get_user_id_by_telegram_id",
            new_callable=AsyncMock,
            return_value=42,
        ),
    ):
        await on_inline_query(iq, session)

    kwargs = iq.answer.call_args.kwargs
    assert kwargs["results"] == []
    assert kwargs["is_personal"] is True
    assert kwargs["button"].text == "No favorites yet — Make a meme"
    assert kwargs["button"].start_parameter == "make"


async def test_inline_query_uses_single_query_and_cache_on_typing() -> None:
    iq1 = _make_inline_query(tg_id=1001, offset="", query="")
    iq2 = _make_inline_query(tg_id=1001, offset="", query="funny")
    session = AsyncMock()
    rows = [
        (30, "sticker", "stk_file_30"),
        (20, "gif", "gif_file_20"),
        (10, "image", "img_file_10"),
    ]

    with (
        patch(
            "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
            new_callable=AsyncMock,
            return_value=(rows, False),
        ) as mock_list,
        patch(
            "memegen.handlers.inline.get_user_id_by_telegram_id",
            new_callable=AsyncMock,
        ) as mock_user_lookup,
    ):
        await on_inline_query(iq1, session)
        await on_inline_query(iq2, session)

    # Only 1 DB query across both inline queries; user lookup not needed at all.
    mock_list.assert_awaited_once_with(
        session=session,
        telegram_id=1001,
        offset=0,
        limit=INLINE_PAGE_SIZE,
    )
    mock_user_lookup.assert_not_awaited()

    kwargs = iq2.answer.call_args.kwargs
    assert kwargs["is_personal"] is True
    assert kwargs["cache_time"] == INLINE_TELEGRAM_CACHE_TIME
    assert kwargs["next_offset"] == ""

    results = kwargs["results"]
    assert len(results) == 3
    assert isinstance(results[0], InlineQueryResultCachedSticker)
    assert results[0].id == "30" and results[0].sticker_file_id == "stk_file_30"
    assert isinstance(results[1], InlineQueryResultCachedMpeg4Gif)
    assert results[1].id == "20" and results[1].mpeg4_file_id == "gif_file_20"
    assert isinstance(results[2], InlineQueryResultCachedPhoto)
    assert results[2].id == "10" and results[2].photo_file_id == "img_file_10"

    # After invalidation, next query hits DB again.
    invalidate_inline_cache(1001)
    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=(rows, False),
    ) as mock_list_after:
        await on_inline_query(_make_inline_query(tg_id=1001), session)
    mock_list_after.assert_awaited_once()


async def test_inline_query_pagination_and_invalid_offset() -> None:
    iq = _make_inline_query(tg_id=1001, offset="not-a-number")
    session = AsyncMock()

    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=([(1, "image", "f1")], True),
    ) as mock_list:
        await on_inline_query(iq, session)

    mock_list.assert_awaited_once_with(
        session=session,
        telegram_id=1001,
        offset=0,
        limit=INLINE_PAGE_SIZE,
    )
    assert iq.answer.call_args.kwargs["next_offset"] == str(INLINE_PAGE_SIZE)

    iq2 = _make_inline_query(tg_id=1001, offset=str(INLINE_PAGE_SIZE))
    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=([(2, "image", "f2")], False),
    ) as mock_list2:
        await on_inline_query(iq2, session)

    mock_list2.assert_awaited_once_with(
        session=session,
        telegram_id=1001,
        offset=INLINE_PAGE_SIZE,
        limit=INLINE_PAGE_SIZE,
    )
    assert iq2.answer.call_args.kwargs["next_offset"] == ""


async def test_inline_falls_back_to_cached_gif_and_remembers_preference() -> None:
    iq = _make_inline_query(tg_id=1001)
    iq.answer = AsyncMock(
        side_effect=[
            TelegramBadRequest(method=MagicMock(), message="Bad Request: WEBPAGE_MEDIA_EMPTY"),
            True,
        ]
    )
    session = AsyncMock()
    rows = [(20, "gif", "gif_file_20"), (10, "image", "img_file_10")]

    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=(rows, False),
    ):
        await on_inline_query(iq, session)

    assert iq.answer.await_count == 2
    first_results = iq.answer.call_args_list[0].kwargs["results"]
    second_results = iq.answer.call_args_list[1].kwargs["results"]
    assert isinstance(first_results[0], InlineQueryResultCachedMpeg4Gif)
    assert isinstance(second_results[0], InlineQueryResultCachedGif)

    # Next query uses InlineQueryResultCachedGif directly on first try.
    iq2 = _make_inline_query(tg_id=1001)
    await on_inline_query(iq2, session)
    iq2.answer.assert_awaited_once()
    assert isinstance(iq2.answer.call_args.kwargs["results"][0], InlineQueryResultCachedGif)


async def test_inline_mixed_sticker_fallback_and_kind_filter() -> None:
    iq = _make_inline_query(tg_id=1001)
    iq.answer = AsyncMock(
        side_effect=[
            TelegramBadRequest(method=MagicMock(), message="Bad Request: STICKER_DOCUMENT_INVALID"),
            True,
        ]
    )
    session = AsyncMock()
    rows = [(30, "sticker", "stk_30"), (10, "image", "img_10")]

    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=(rows, False),
    ):
        await on_inline_query(iq, session)

    assert iq.answer.await_count == 2
    fallback_results = iq.answer.call_args_list[1].kwargs["results"]
    assert len(fallback_results) == 1
    assert isinstance(fallback_results[0], InlineQueryResultCachedPhoto)

    # Typing 'sticker' filters cached favorites cleanly.
    iq_filter = _make_inline_query(tg_id=1001, query="sticker")
    await on_inline_query(iq_filter, session)
    filtered = iq_filter.answer.call_args.kwargs["results"]
    assert len(filtered) == 1
    assert isinstance(filtered[0], InlineQueryResultCachedSticker)


async def test_inline_filters_out_foreign_bot_file_ids_and_keeps_valid_ones() -> None:
    iq = _make_inline_query(tg_id=1001)
    bad = TelegramBadRequest(method=MagicMock(), message="Bad Request: DOCUMENT_INVALID")
    iq.answer = AsyncMock(side_effect=[bad, bad, True])

    async def _fake_get_file(fid: str):
        if fid == "old_bot_gif":
            raise bad
        return SimpleNamespace(file_id=fid)

    iq.bot = MagicMock()
    iq.bot.get_file = AsyncMock(side_effect=_fake_get_file)
    session = AsyncMock()
    rows = [
        (111, "gif", "new_bot_gif"),
        (109, "gif", "old_bot_gif"),
    ]

    with patch(
        "memegen.handlers.inline.list_favorite_memes_by_telegram_id",
        new_callable=AsyncMock,
        return_value=(rows, False),
    ):
        await on_inline_query(iq, session)

    final_results = iq.answer.call_args.kwargs["results"]
    assert len(final_results) == 1
    assert final_results[0].id == "111"
