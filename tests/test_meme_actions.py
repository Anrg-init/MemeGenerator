from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from memegen.handlers.meme_actions import on_download_meme, on_toggle_favorite
from memegen.keyboards import MemeAction, MemeActionCallback, meme_actions_keyboard


def test_meme_actions_keyboard_labels() -> None:
    kb_off = meme_actions_keyboard(10, is_favorite=False)
    kb_on = meme_actions_keyboard(10, is_favorite=True)

    assert [b.text for row in kb_off.inline_keyboard for b in row] == [
        "⭐ Save to Favorites",
        "⬇ Download",
        "📁 Add to Collection",
    ]
    assert [b.text for row in kb_on.inline_keyboard for b in row] == [
        "✅ Saved in Favorites",
        "⬇ Download",
        "📁 Add to Collection",
    ]


async def test_on_toggle_favorite_updates_keyboard() -> None:
    callback = MagicMock()
    callback.from_user = SimpleNamespace(id=1001, username="tester")
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.edit_reply_markup = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.meme_actions.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.meme_actions.toggle_meme_favorite",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_toggle,
        patch("memegen.handlers.meme_actions.invalidate_inline_cache") as mock_invalidate,
    ):
        await on_toggle_favorite(
            callback=callback,
            callback_data=MemeActionCallback(action=MemeAction.TOGGLE_FAVORITE, meme_id=10),
            session=session,
        )

    mock_toggle.assert_awaited_once_with(session=session, meme_id=10, user_id=7)
    mock_invalidate.assert_called_once_with(1001)
    markup = callback.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].text == "✅ Saved in Favorites"
    callback.answer.assert_awaited_once_with("Saved to Favorites!")


async def test_on_toggle_favorite_rejects_unowned_meme() -> None:
    callback = MagicMock()
    callback.from_user = SimpleNamespace(id=1002, username="intruder")
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.edit_reply_markup = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.meme_actions.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=99),
        ),
        patch(
            "memegen.handlers.meme_actions.toggle_meme_favorite",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        await on_toggle_favorite(
            callback=callback,
            callback_data=MemeActionCallback(action=MemeAction.TOGGLE_FAVORITE, meme_id=10),
            session=session,
        )

    callback.message.edit_reply_markup.assert_not_awaited()
    callback.answer.assert_awaited_once_with("Meme not found.", show_alert=True)


async def test_on_download_meme_sends_document_for_owner() -> None:
    callback = MagicMock()
    callback.from_user = SimpleNamespace(id=1001, username="tester")
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer_document = AsyncMock()
    callback.message.answer = AsyncMock()
    session = AsyncMock()

    bot = MagicMock()

    async def fake_download(file_id: str, destination: BytesIO) -> None:
        assert file_id == "tg_meme_file_10"
        destination.write(b"fake-jpeg-bytes")

    bot.download = AsyncMock(side_effect=fake_download)

    with (
        patch(
            "memegen.handlers.meme_actions.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.meme_actions.get_user_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=10, kind="image", file_id="tg_meme_file_10"),
        ),
    ):
        await on_download_meme(
            callback=callback,
            callback_data=MemeActionCallback(action=MemeAction.DOWNLOAD, meme_id=10),
            bot=bot,
            session=session,
        )

    callback.answer.assert_awaited_once_with("Sending file...")
    callback.message.answer_document.assert_awaited_once()
    doc = callback.message.answer_document.call_args.kwargs["document"]
    assert doc.filename == "meme_10.jpg"
    assert doc.data == b"fake-jpeg-bytes"


async def test_on_download_meme_rejects_unowned_meme() -> None:
    callback = MagicMock()
    callback.from_user = SimpleNamespace(id=1002, username="intruder")
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer_document = AsyncMock()
    session = AsyncMock()
    bot = MagicMock()

    with (
        patch(
            "memegen.handlers.meme_actions.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=99),
        ),
        patch(
            "memegen.handlers.meme_actions.get_user_meme",
            new_callable=AsyncMock,
            return_value=None,
        ),
    ):
        await on_download_meme(
            callback=callback,
            callback_data=MemeActionCallback(action=MemeAction.DOWNLOAD, meme_id=10),
            bot=bot,
            session=session,
        )

    callback.message.answer_document.assert_not_awaited()
    callback.answer.assert_awaited_once_with("Meme not found.", show_alert=True)



async def test_on_download_meme_detects_webm_sticker_extension() -> None:
    callback = MagicMock()
    callback.from_user = SimpleNamespace(id=1001, username="tester")
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer_document = AsyncMock()
    callback.message.answer = AsyncMock()
    session = AsyncMock()

    bot = MagicMock()
    bot.download = AsyncMock(
        side_effect=lambda _fid, destination: destination.write(b"\x1a\x45\xdf\xa3webm-bytes")
    )

    with (
        patch(
            "memegen.handlers.meme_actions.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.meme_actions.get_user_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=15, kind="sticker", file_id="tg_webm_15"),
        ),
    ):
        await on_download_meme(
            callback=callback,
            callback_data=MemeActionCallback(action=MemeAction.DOWNLOAD, meme_id=15),
            bot=bot,
            session=session,
        )

    doc = callback.message.answer_document.call_args.kwargs["document"]
    assert doc.filename == "meme_15.webm"
