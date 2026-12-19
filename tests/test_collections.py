from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from memegen.handlers.collections import (
    cmd_collections,
    on_back_to_meme,
    on_collection_name_received,
    on_confirm_delete_collection,
    on_open_collection_picker,
    on_prompt_delete_collection,
    on_start_create_collection,
    on_toggle_meme_collection,
    on_view_collection,
)
from memegen.keyboards import (
    CollectionAction,
    CollectionCallback,
    MemeAction,
    MemeActionCallback,
)
from memegen.repositories.collections import CollectionDuplicateError
from memegen.states import CollectionStates


async def test_cmd_collections_lists_or_prompts_empty() -> None:
    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=1001, username="tester")
    msg.answer = AsyncMock()
    session = AsyncMock()
    state = AsyncMock()

    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.list_user_collections",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        await cmd_collections(msg, session, state)

    state.clear.assert_awaited_once()
    assert "no collections found" in msg.answer.call_args.args[0].lower()
    markup = msg.answer.call_args.kwargs["reply_markup"]
    assert [b.text for row in markup.inline_keyboard for b in row] == ["➕ Create Collection"]


async def test_on_open_collection_picker_shows_ticks_or_create_prompt() -> None:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=1001, username="tester")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_reply_markup = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.get_user_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=55, is_favorite=False),
        ),
        patch(
            "memegen.handlers.collections.list_user_collections",
            new_callable=AsyncMock,
            return_value=[SimpleNamespace(id=1, name="Funny"), SimpleNamespace(id=2, name="Work")],
        ),
        patch(
            "memegen.handlers.collections.list_meme_collection_ids",
            new_callable=AsyncMock,
            return_value={1},
        ),
    ):
        await on_open_collection_picker(
            cb,
            MemeActionCallback(action=MemeAction.ADD_TO_COLLECTION, meme_id=55),
            session,
        )

    markup = cb.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    labels = [b.text for row in markup.inline_keyboard for b in row]
    assert labels == ["✅ Funny", "📁 Work", "➕ New Collection", "⬅ Back"]


async def test_on_toggle_meme_collection_adds_and_updates_picker() -> None:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=1001, username="tester")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_reply_markup = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.get_user_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=55),
        ),
        patch(
            "memegen.handlers.collections.get_user_collection",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=2, name="Work"),
        ),
        patch(
            "memegen.handlers.collections.list_meme_collection_ids",
            new_callable=AsyncMock,
            return_value=set(),
        ),
        patch(
            "memegen.handlers.collections.add_meme_to_collection",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_add,
        patch(
            "memegen.handlers.collections.list_user_collections",
            new_callable=AsyncMock,
            return_value=[SimpleNamespace(id=2, name="Work")],
        ),
    ):
        await on_toggle_meme_collection(
            cb,
            CollectionCallback(action=CollectionAction.PICK_TOGGLE, collection_id=2, meme_id=55),
            session,
        )

    mock_add.assert_awaited_once_with(session=session, collection_id=2, meme_id=55, user_id=7)
    markup = cb.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].text == "✅ Work"
    cb.answer.assert_awaited_once_with("Added to 'Work'!")


async def test_on_back_to_meme_restores_actions_keyboard() -> None:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=1001, username="tester")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_reply_markup = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.get_user_meme",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=55, is_favorite=True),
        ),
    ):
        await on_back_to_meme(
            cb,
            CollectionCallback(action=CollectionAction.BACK_TO_MEME, meme_id=55),
            session,
        )

    markup = cb.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    assert [b.text for row in markup.inline_keyboard for b in row] == [
        "✅ Saved in Favorites",
        "⬇ Download",
        "📁 Add to Collection",
    ]


async def test_create_collection_from_meme_auto_adds_and_handles_duplicate() -> None:
    cb = MagicMock()
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.chat = SimpleNamespace(id=777)
    cb.message.message_id = 888
    cb.message.answer = AsyncMock()
    state = AsyncMock()

    await on_start_create_collection(
        cb,
        CollectionCallback(action=CollectionAction.NEW, meme_id=55),
        state,
    )
    state.set_state.assert_awaited_once_with(CollectionStates.waiting_name)

    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=1001, username="tester")
    msg.text = "Funny"
    msg.answer = AsyncMock()
    bot = MagicMock()
    bot.edit_message_reply_markup = AsyncMock()
    session = AsyncMock()

    # Duplicate name keeps waiting_name state
    state.reset_mock()
    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.create_collection",
            new_callable=AsyncMock,
            side_effect=CollectionDuplicateError("You already have a collection named 'Funny'."),
        ),
    ):
        await on_collection_name_received(msg, bot, session, state)

    state.clear.assert_not_awaited()
    assert "already have a collection" in msg.answer.call_args.args[0].lower()

    # Valid new collection creates + auto-adds meme + updates picker
    msg.answer.reset_mock()
    state.get_data = AsyncMock(
        return_value={"pending_meme_id": 55, "picker_chat_id": 777, "picker_message_id": 888}
    )
    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.create_collection",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=9, name="Funny"),
        ),
        patch(
            "memegen.handlers.collections.add_meme_to_collection",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_add,
        patch(
            "memegen.handlers.collections.list_user_collections",
            new_callable=AsyncMock,
            return_value=[SimpleNamespace(id=9, name="Funny")],
        ),
        patch(
            "memegen.handlers.collections.list_meme_collection_ids",
            new_callable=AsyncMock,
            return_value={9},
        ),
    ):
        await on_collection_name_received(msg, bot, session, state)

    mock_add.assert_awaited_once_with(session=session, collection_id=9, meme_id=55, user_id=7)
    bot.edit_message_reply_markup.assert_awaited_once()
    state.clear.assert_awaited_once()
    assert "added your meme" in msg.answer.call_args.args[0].lower()


async def test_view_and_delete_collection_flow() -> None:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=1001, username="tester")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.answer = AsyncMock()
    cb.message.answer_photo = AsyncMock()
    cb.message.answer_animation = AsyncMock()
    cb.message.answer_sticker = AsyncMock()
    session = AsyncMock()

    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.get_user_collection",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=3, name="Squad"),
        ),
        patch(
            "memegen.handlers.collections.list_collection_memes",
            new_callable=AsyncMock,
            return_value=(
                [(1, "image", "f1", False), (2, "gif", "f2", True), (3, "sticker", "f3", False)],
                False,
            ),
        ),
    ):
        await on_view_collection(
            cb,
            CollectionCallback(action=CollectionAction.VIEW, collection_id=3),
            session,
        )

    cb.message.answer_photo.assert_awaited_once()
    assert cb.message.answer_photo.call_args.kwargs["photo"] == "f1"
    photo_kb = cb.message.answer_photo.call_args.kwargs["reply_markup"]
    assert [b.text for row in photo_kb.inline_keyboard for b in row][0] == "⭐ Save to Favorites"

    cb.message.answer_animation.assert_awaited_once()
    assert cb.message.answer_animation.call_args.kwargs["animation"] == "f2"
    anim_kb = cb.message.answer_animation.call_args.kwargs["reply_markup"]
    assert [b.text for row in anim_kb.inline_keyboard for b in row][0] == "✅ Saved in Favorites"

    cb.message.answer_sticker.assert_awaited_once()
    assert cb.message.answer_sticker.call_args.kwargs["sticker"] == "f3"
    stk_kb = cb.message.answer_sticker.call_args.kwargs["reply_markup"]
    assert [b.text for row in stk_kb.inline_keyboard for b in row][0] == "⭐ Save to Favorites"

    cb.message.answer.assert_awaited_once()

    cb.message.answer.reset_mock()
    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.get_user_collection",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=3, name="Squad"),
        ),
    ):
        await on_prompt_delete_collection(
            cb,
            CollectionCallback(action=CollectionAction.DELETE, collection_id=3),
            session,
        )
    assert "will not be deleted" in cb.message.answer.call_args.args[0].lower()

    cb.message.answer.reset_mock()
    with (
        patch(
            "memegen.handlers.collections.upsert_user",
            new_callable=AsyncMock,
            return_value=SimpleNamespace(id=7),
        ),
        patch(
            "memegen.handlers.collections.delete_user_collection",
            new_callable=AsyncMock,
            return_value=True,
        ) as mock_del,
        patch(
            "memegen.handlers.collections.list_user_collections",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        await on_confirm_delete_collection(
            cb,
            CollectionCallback(action=CollectionAction.CONFIRM_DELETE, collection_id=3),
            session,
        )
    mock_del.assert_awaited_once_with(session=session, collection_id=3, user_id=7)
    assert "collection deleted" in cb.message.answer.call_args.args[0].lower()
