from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.handlers.editor.common import get_text_prompt, process_meme_text
from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.services.media import (
    MAX_IMAGE_FILE_BYTES,
    create_image_meme,
    is_supported_image_document,
)
from memegen.states import EditorStates

router = Router(name="editor_image")


@router.message(
    StateFilter(EditorStates.waiting_image, EditorStates.waiting_image_text),
    F.photo,
)
async def on_image_photo(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a Telegram photo (largest resolution) and ask for meme text."""
    if not message.photo:
        return
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > MAX_IMAGE_FILE_BYTES:
        await message.answer(t("editor.image.too_large", lang))
        return

    # Keep uploaded file_id only in FSM RAM, never in the database.
    await state.update_data(source_file_id=photo.file_id)
    await state.set_state(EditorStates.waiting_image_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_image, EditorStates.waiting_image_text),
    F.document,
)
async def on_image_document(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a JPG, PNG, or WebP document and reject any other document type."""
    doc = message.document
    if doc is None or not is_supported_image_document(doc.mime_type, doc.file_name):
        await message.answer(t("editor.image.unsupported", lang))
        return

    if doc.file_size and doc.file_size > MAX_IMAGE_FILE_BYTES:
        await message.answer(t("editor.image.too_large", lang))
        return

    await state.update_data(source_file_id=doc.file_id)
    await state.set_state(EditorStates.waiting_image_text)
    await message.answer(get_text_prompt(lang))


@router.message(StateFilter(EditorStates.waiting_image))
async def on_invalid_image_input(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Reject non-image media while waiting for an image."""
    await message.answer(t("editor.image.unsupported", lang))


@router.message(StateFilter(EditorStates.waiting_image_text), F.text)
async def on_image_text(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Download the pending image, render the meme, reply, and store final file_id."""
    await process_meme_text(
        message,
        bot,
        session,
        state,
        kind="image",
        max_bytes=MAX_IMAGE_FILE_BYTES,
        retry_state=EditorStates.waiting_image,
        retry_label="image",
        render_fn=lambda raw, txt, _data: create_image_meme(raw, txt),
        send_fn=lambda out, caption: message.answer_photo(
            photo=BufferedInputFile(out, filename="meme.jpg"),
            caption=caption,
        ),
        lang=lang,
    )


@router.message(StateFilter(EditorStates.waiting_image_text))
async def on_non_text_while_waiting_text(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Remind the user to send text (or a replacement image) while in text step."""
    await message.answer(t("editor.image.need_text", lang))
