from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.keyboards import (
    CollectionAction,
    CollectionCallback,
    MemeAction,
    MemeActionCallback,
    collection_confirm_delete_keyboard,
    collection_detail_keyboard,
    collection_picker_keyboard,
    collections_list_keyboard,
    meme_actions_keyboard,
)
from memegen.repositories.collections import (
    CollectionDuplicateError,
    CollectionValidationError,
    add_meme_to_collection,
    create_collection,
    delete_user_collection,
    get_user_collection,
    list_collection_memes,
    list_meme_collection_ids,
    list_user_collections,
    remove_meme_from_collection,
)
from memegen.repositories.memes import get_user_meme
from memegen.repositories.users import upsert_user
from memegen.states import CollectionStates

logger = logging.getLogger(__name__)

router = Router(name="collections")

COLLECTION_PAGE_SIZE = 5


async def _send_cached_meme(
    message: Message,
    *,
    meme_id: int,
    kind: str,
    file_id: str,
    is_favorite: bool,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send one saved meme from a collection with favorite/download/collection buttons."""
    reply_markup = meme_actions_keyboard(meme_id, is_favorite=is_favorite, lang=lang)
    if kind == "image":
        await message.answer_photo(photo=file_id, reply_markup=reply_markup)
    elif kind == "gif":
        await message.answer_animation(animation=file_id, reply_markup=reply_markup)
    elif kind == "sticker":
        await message.answer_sticker(sticker=file_id, reply_markup=reply_markup)


@router.message(Command("collections"))
async def cmd_collections(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """List the user's collections or prompt to create one."""
    if message.from_user is None:
        return

    await state.clear()
    user = await upsert_user(
        session=session,
        telegram_id=message.from_user.id,
        username=message.from_user.username,
    )
    collections = await list_user_collections(session=session, user_id=user.id)
    text = (
        t("collections.title", lang)
        if collections
        else t("collections.empty", lang)
    )
    await message.answer(
        text,
        reply_markup=collections_list_keyboard(collections, lang=lang),
    )


@router.callback_query(MemeActionCallback.filter(F.action == MemeAction.ADD_TO_COLLECTION))
async def on_open_collection_picker(
    callback: CallbackQuery,
    callback_data: MemeActionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Replace the meme action buttons with the user's collection picker."""
    if callback.from_user is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    meme = await get_user_meme(
        session=session,
        meme_id=callback_data.meme_id,
        user_id=user.id,
    )
    if meme is None:
        await callback.answer(t("meme.not_found", lang), show_alert=True)
        return

    collections = await list_user_collections(session=session, user_id=user.id)
    member_ids = await list_meme_collection_ids(
        session=session,
        meme_id=meme.id,
        user_id=user.id,
    )

    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=collection_picker_keyboard(
                    meme.id,
                    collections,
                    member_ids,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            pass

    if not collections:
        await callback.answer(t("collections.toast.none", lang))
    else:
        await callback.answer(t("collections.toast.choose", lang))


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.BACK_TO_MEME))
async def on_back_to_meme(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Restore the main 3 action buttons beneath the meme."""
    if callback.from_user is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    meme = await get_user_meme(
        session=session,
        meme_id=callback_data.meme_id,
        user_id=user.id,
    )
    if meme is None:
        await callback.answer(t("meme.not_found", lang), show_alert=True)
        return

    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=meme_actions_keyboard(
                    meme.id,
                    is_favorite=meme.is_favorite,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            pass
    await callback.answer()


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.PICK_TOGGLE))
async def on_toggle_meme_collection(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Add or remove the meme from the selected owned collection."""
    if callback.from_user is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    meme = await get_user_meme(
        session=session,
        meme_id=callback_data.meme_id,
        user_id=user.id,
    )
    collection = await get_user_collection(
        session=session,
        collection_id=callback_data.collection_id,
        user_id=user.id,
    )
    if meme is None or collection is None:
        await callback.answer(t("collections.pair_not_found", lang), show_alert=True)
        return

    member_ids = await list_meme_collection_ids(
        session=session,
        meme_id=meme.id,
        user_id=user.id,
    )
    if collection.id in member_ids:
        await remove_meme_from_collection(
            session=session,
            collection_id=collection.id,
            meme_id=meme.id,
            user_id=user.id,
        )
        member_ids.discard(collection.id)
        notice = t("collections.removed_from", lang, name=collection.name)
    else:
        await add_meme_to_collection(
            session=session,
            collection_id=collection.id,
            meme_id=meme.id,
            user_id=user.id,
        )
        member_ids.add(collection.id)
        notice = t("collections.added_to", lang, name=collection.name)

    collections = await list_user_collections(session=session, user_id=user.id)
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=collection_picker_keyboard(
                    meme.id,
                    collections,
                    member_ids,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            pass

    await callback.answer(notice)


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.NEW))
async def on_start_create_collection(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Prompt the user for a new collection name (optionally linked to a pending meme)."""
    picker_chat_id = callback.message.chat.id if callback.message is not None else None
    picker_message_id = callback.message.message_id if callback.message is not None else None

    await state.update_data(
        pending_meme_id=callback_data.meme_id,
        picker_chat_id=picker_chat_id,
        picker_message_id=picker_message_id,
    )
    await state.set_state(CollectionStates.waiting_name)
    await callback.answer()
    if callback.message is not None:
        await callback.message.answer(t("collections.prompt_name", lang))


@router.message(
    StateFilter(CollectionStates.waiting_name),
    F.text,
    ~F.text.startswith("/"),
)
async def on_collection_name_received(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Create the collection and auto-add the pending meme if triggered from one."""
    if message.from_user is None or message.text is None:
        return

    user = await upsert_user(
        session=session,
        telegram_id=message.from_user.id,
        username=message.from_user.username,
    )
    try:
        collection = await create_collection(
            session=session,
            user_id=user.id,
            raw_name=message.text,
        )
    except CollectionValidationError:
        err_msg = t("collections.err.invalid_name", lang)
        await message.answer(t("collections.prompt_name_retry", lang, error=err_msg))
        return
    except CollectionDuplicateError:
        err_msg = t("collections.err.duplicate", lang, name=message.text.strip())
        await message.answer(t("collections.prompt_name_retry", lang, error=err_msg))
        return

    data = await state.get_data()
    pending_meme_id = int(data.get("pending_meme_id") or 0)
    picker_chat_id = data.get("picker_chat_id")
    picker_message_id = data.get("picker_message_id")
    await state.clear()

    safe_name = html.escape(collection.name)
    if pending_meme_id > 0:
        added = await add_meme_to_collection(
            session=session,
            collection_id=collection.id,
            meme_id=pending_meme_id,
            user_id=user.id,
        )
        if added and picker_chat_id and picker_message_id:
            collections = await list_user_collections(session=session, user_id=user.id)
            member_ids = await list_meme_collection_ids(
                session=session,
                meme_id=pending_meme_id,
                user_id=user.id,
            )
            try:
                await bot.edit_message_reply_markup(
                    chat_id=picker_chat_id,
                    message_id=picker_message_id,
                    reply_markup=collection_picker_keyboard(
                        pending_meme_id,
                        collections,
                        member_ids,
                        lang=lang,
                    ),
                )
            except TelegramBadRequest:
                pass
        await message.answer(t("collections.created_and_added", lang, name=safe_name))
        return

    collections = await list_user_collections(session=session, user_id=user.id)
    await message.answer(
        t("collections.created", lang, name=safe_name),
        reply_markup=collections_list_keyboard(collections, lang=lang),
    )


@router.message(StateFilter(CollectionStates.waiting_name))
async def on_non_text_collection_name(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Remind the user to send text for the collection name."""
    await message.answer(t("collections.need_text_name", lang))


@router.callback_query(
    CollectionCallback.filter(F.action.in_({CollectionAction.VIEW, CollectionAction.PAGE}))
)
async def on_view_collection(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send a page of memes belonging to the selected collection."""
    if callback.from_user is None or callback.message is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    collection = await get_user_collection(
        session=session,
        collection_id=callback_data.collection_id,
        user_id=user.id,
    )
    if collection is None:
        await callback.answer(t("collections.not_found", lang), show_alert=True)
        return

    offset = max(0, callback_data.offset)
    items, has_more = await list_collection_memes(
        session=session,
        collection_id=collection.id,
        user_id=user.id,
        offset=offset,
        limit=COLLECTION_PAGE_SIZE,
    )
    await callback.answer()

    safe_name = html.escape(collection.name)
    if not items and offset == 0:
        await callback.message.answer(
            t("collections.detail_empty", lang, name=safe_name),
            reply_markup=collection_detail_keyboard(collection.id, lang=lang),
        )
        return

    for meme_id, kind, file_id, is_favorite in items:
        try:
            await _send_cached_meme(
                callback.message,
                meme_id=meme_id,
                kind=kind,
                file_id=file_id,
                is_favorite=is_favorite,
                lang=lang,
            )
        except TelegramBadRequest:
            logger.warning("Failed to send cached meme from collection_id=%s", collection.id)

    await callback.message.answer(
        f"📁 <b>{safe_name}</b>",
        reply_markup=collection_detail_keyboard(
            collection.id,
            offset=offset,
            has_more=has_more,
            page_size=COLLECTION_PAGE_SIZE,
            lang=lang,
        ),
    )


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.DELETE))
async def on_prompt_delete_collection(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Ask for confirmation before deleting a collection."""
    if callback.from_user is None or callback.message is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    collection = await get_user_collection(
        session=session,
        collection_id=callback_data.collection_id,
        user_id=user.id,
    )
    if collection is None:
        await callback.answer(t("collections.not_found", lang), show_alert=True)
        return

    await callback.answer()
    safe_name = html.escape(collection.name)
    await callback.message.answer(
        t("collections.confirm_delete", lang, name=safe_name),
        reply_markup=collection_confirm_delete_keyboard(collection.id, lang=lang),
    )


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.CONFIRM_DELETE))
async def on_confirm_delete_collection(
    callback: CallbackQuery,
    callback_data: CollectionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Delete the owned collection and show the updated list."""
    if callback.from_user is None or callback.message is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    deleted = await delete_user_collection(
        session=session,
        collection_id=callback_data.collection_id,
        user_id=user.id,
    )
    if not deleted:
        await callback.answer(t("collections.not_found", lang), show_alert=True)
        return

    collections = await list_user_collections(session=session, user_id=user.id)
    await callback.answer(t("collections.deleted_toast", lang))
    text = (
        t("collections.deleted_list", lang)
        if collections
        else t("collections.deleted_none", lang)
    )
    await callback.message.answer(
        text,
        reply_markup=collections_list_keyboard(collections, lang=lang),
    )


@router.callback_query(CollectionCallback.filter(F.action == CollectionAction.BACK_TO_LIST))
async def on_back_to_collections_list(
    callback: CallbackQuery,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Show the user's collections list again."""
    if callback.from_user is None or callback.message is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    collections = await list_user_collections(session=session, user_id=user.id)
    await callback.answer()
    text = (
        t("collections.title", lang)
        if collections
        else t("collections.empty", lang)
    )
    await callback.message.answer(
        text,
        reply_markup=collections_list_keyboard(collections, lang=lang),
    )
