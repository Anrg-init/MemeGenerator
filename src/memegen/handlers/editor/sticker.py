from __future__ import annotations

from collections.abc import Awaitable

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.handlers.editor.common import (
    get_text_prompt,
    process_meme_text,
    resolve_video_ext,
)
from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.services.media import (
    MAX_STICKER_FILE_BYTES,
    create_sticker_meme,
    create_video_sticker_meme,
    is_supported_image_document,
    is_supported_video_sticker_document,
)
from memegen.states import EditorStates

router = Router(name="editor_sticker")


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.sticker,
)
async def on_sticker_input(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a static or video sticker (reject Lottie .tgs) and ask for text."""
    sticker = message.sticker
    if sticker is None:
        return
    if sticker.is_animated:
        await message.answer(t("editor.sticker.animated_unsupported", lang))
        return
    if sticker.file_size and sticker.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.too_large", lang))
        return

    sticker_kind = "video" if sticker.is_video else "static"
    source_ext = ".webm" if sticker.is_video else ".webp"
    await state.update_data(
        source_file_id=sticker.file_id,
        sticker_kind=sticker_kind,
        source_ext=source_ext,
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.photo,
)
async def on_sticker_photo(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a photo in sticker mode and convert it to a static WebP sticker."""
    if not message.photo:
        return
    photo = message.photo[-1]
    if photo.file_size and photo.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.image_too_large", lang))
        return

    await state.update_data(
        source_file_id=photo.file_id,
        sticker_kind="static",
        source_ext=".jpg",
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.animation,
)
async def on_sticker_animation(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a GIF/animation in sticker mode and convert it to a <=2.8s WebM sticker."""
    anim = message.animation
    if anim is None:
        return
    if anim.file_size and anim.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.gif_too_large", lang))
        return

    source_ext = resolve_video_ext(anim.mime_type, anim.file_name)
    await state.update_data(
        source_file_id=anim.file_id,
        sticker_kind="video",
        source_ext=source_ext,
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.video,
)
async def on_sticker_video(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept an uploaded MP4/small video in sticker mode and trim to <=2.8s WebM."""
    video = message.video
    if video is None:
        return
    if video.file_size and video.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.file_too_large", lang))
        return

    source_ext = resolve_video_ext(video.mime_type, video.file_name)
    await state.update_data(
        source_file_id=video.file_id,
        sticker_kind="video",
        source_ext=source_ext,
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.video_note,
)
async def on_sticker_video_note(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a Telegram video note in sticker mode and convert to <=2.8s WebM."""
    vnote = message.video_note
    if vnote is None:
        return
    if vnote.file_size and vnote.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.file_too_large", lang))
        return

    await state.update_data(
        source_file_id=vnote.file_id,
        sticker_kind="video",
        source_ext=".mp4",
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_sticker, EditorStates.waiting_sticker_text),
    F.document,
)
async def on_sticker_document(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept image or GIF/MP4/WebM documents in sticker mode."""
    doc = message.document
    if doc is None:
        await message.answer(t("editor.sticker.unsupported", lang))
        return

    if is_supported_image_document(doc.mime_type, doc.file_name):
        sticker_kind = "static"
        source_ext = ".png"
    elif is_supported_video_sticker_document(doc.mime_type, doc.file_name):
        sticker_kind = "video"
        source_ext = resolve_video_ext(doc.mime_type, doc.file_name)
    else:
        await message.answer(t("editor.sticker.unsupported", lang))
        return

    if doc.file_size and doc.file_size > MAX_STICKER_FILE_BYTES:
        await message.answer(t("editor.sticker.file_too_large", lang))
        return

    await state.update_data(
        source_file_id=doc.file_id,
        sticker_kind=sticker_kind,
        source_ext=source_ext,
    )
    await state.set_state(EditorStates.waiting_sticker_text)
    await message.answer(get_text_prompt(lang))


@router.message(StateFilter(EditorStates.waiting_sticker))
async def on_invalid_sticker_input(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Reject unsupported media while waiting for sticker input."""
    await message.answer(t("editor.sticker.unsupported", lang))


@router.message(StateFilter(EditorStates.waiting_sticker_text), F.text)
async def on_sticker_text(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Render static (WebP) or video (WebM) sticker meme, reply, and save file_id."""
    data = await state.get_data()
    is_video = data.get("sticker_kind") == "video"

    def _render(raw: bytes, txt: str, state_data: dict[str, object]) -> Awaitable[bytes]:
        if state_data.get("sticker_kind") == "video":
            return create_video_sticker_meme(
                raw,
                txt,
                source_ext=str(state_data.get("source_ext") or ".webm"),
            )
        return create_sticker_meme(raw, txt)

    await process_meme_text(
        message,
        bot,
        session,
        state,
        kind="sticker",
        max_bytes=MAX_STICKER_FILE_BYTES,
        retry_state=EditorStates.waiting_sticker,
        retry_label="sticker",
        render_fn=_render,
        send_fn=lambda out, _caption: message.answer_sticker(
            sticker=BufferedInputFile(out, filename="meme.webm" if is_video else "meme.webp"),
        ),
        lang=lang,
    )


@router.message(StateFilter(EditorStates.waiting_sticker_text))
async def on_non_text_while_waiting_sticker_text(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Remind the user to send text (or replacement media) while in sticker text step."""
    await message.answer(t("editor.sticker.need_text", lang))
