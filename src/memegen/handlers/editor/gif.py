from __future__ import annotations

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
    MAX_GIF_DURATION_SECONDS,
    MAX_GIF_FILE_BYTES,
    create_gif_meme,
    is_supported_gif_document,
)
from memegen.states import EditorStates

router = Router(name="editor_gif")


def _unsupported_gif_msg(lang: str) -> str:
    return t(
        "editor.gif.unsupported",
        lang,
        max_mb=MAX_GIF_FILE_BYTES // (1024 * 1024),
        max_sec=int(MAX_GIF_DURATION_SECONDS),
    )


@router.message(
    StateFilter(EditorStates.waiting_gif, EditorStates.waiting_gif_text),
    F.animation,
)
async def on_gif_animation(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a Telegram animation (GIF) within size/duration limits and ask for text."""
    anim = message.animation
    if anim is None:
        return
    if anim.file_size and anim.file_size > MAX_GIF_FILE_BYTES:
        await message.answer(t("editor.gif.too_large", lang))
        return
    if anim.duration and anim.duration > MAX_GIF_DURATION_SECONDS:
        await message.answer(
            t("editor.gif.too_long", lang, max_sec=int(MAX_GIF_DURATION_SECONDS))
        )
        return

    source_ext = resolve_video_ext(anim.mime_type, anim.file_name)
    await state.update_data(source_file_id=anim.file_id, source_ext=source_ext)
    await state.set_state(EditorStates.waiting_gif_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_gif, EditorStates.waiting_gif_text),
    F.video,
)
async def on_gif_video(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept an uploaded MP4/small video within size/duration limits and ask for text."""
    video = message.video
    if video is None:
        return
    if video.file_size and video.file_size > MAX_GIF_FILE_BYTES:
        await message.answer(t("editor.gif.too_large", lang))
        return
    if video.duration and video.duration > MAX_GIF_DURATION_SECONDS:
        await message.answer(
            t("editor.gif.too_long", lang, max_sec=int(MAX_GIF_DURATION_SECONDS))
        )
        return

    source_ext = resolve_video_ext(video.mime_type, video.file_name)
    await state.update_data(source_file_id=video.file_id, source_ext=source_ext)
    await state.set_state(EditorStates.waiting_gif_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_gif, EditorStates.waiting_gif_text),
    F.video_note,
)
async def on_gif_video_note(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a Telegram video note within size/duration limits and ask for text."""
    vnote = message.video_note
    if vnote is None:
        return
    if vnote.file_size and vnote.file_size > MAX_GIF_FILE_BYTES:
        await message.answer(t("editor.gif.too_large", lang))
        return
    if vnote.duration and vnote.duration > MAX_GIF_DURATION_SECONDS:
        await message.answer(
            t("editor.gif.too_long", lang, max_sec=int(MAX_GIF_DURATION_SECONDS))
        )
        return

    await state.update_data(source_file_id=vnote.file_id, source_ext=".mp4")
    await state.set_state(EditorStates.waiting_gif_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_gif, EditorStates.waiting_gif_text),
    F.sticker,
)
async def on_gif_video_sticker(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a video sticker (.webm) in GIF mode; reject static/Lottie stickers."""
    sticker = message.sticker
    if sticker is None or not sticker.is_video:
        await message.answer(_unsupported_gif_msg(lang))
        return
    if sticker.file_size and sticker.file_size > MAX_GIF_FILE_BYTES:
        await message.answer(t("editor.gif.too_large", lang))
        return

    await state.update_data(source_file_id=sticker.file_id, source_ext=".webm")
    await state.set_state(EditorStates.waiting_gif_text)
    await message.answer(get_text_prompt(lang))


@router.message(
    StateFilter(EditorStates.waiting_gif, EditorStates.waiting_gif_text),
    F.document,
)
async def on_gif_document(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Accept a .gif or small .mp4 document and reject any other document type."""
    doc = message.document
    if doc is None or not is_supported_gif_document(doc.mime_type, doc.file_name):
        await message.answer(_unsupported_gif_msg(lang))
        return

    if doc.file_size and doc.file_size > MAX_GIF_FILE_BYTES:
        await message.answer(t("editor.gif.file_too_large", lang))
        return

    source_ext = resolve_video_ext(doc.mime_type, doc.file_name)
    await state.update_data(source_file_id=doc.file_id, source_ext=source_ext)
    await state.set_state(EditorStates.waiting_gif_text)
    await message.answer(get_text_prompt(lang))


@router.message(StateFilter(EditorStates.waiting_gif))
async def on_invalid_gif_input(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Reject non-GIF media while waiting for a GIF."""
    await message.answer(_unsupported_gif_msg(lang))


@router.message(StateFilter(EditorStates.waiting_gif_text), F.text)
async def on_gif_text(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Download the pending GIF/MP4, overlay text via FFmpeg, reply, and save file_id."""
    await process_meme_text(
        message,
        bot,
        session,
        state,
        kind="gif",
        max_bytes=MAX_GIF_FILE_BYTES,
        retry_state=EditorStates.waiting_gif,
        retry_label="GIF",
        render_fn=lambda raw, txt, data: create_gif_meme(
            raw,
            txt,
            source_ext=str(data.get("source_ext") or ".mp4"),
        ),
        send_fn=lambda out, caption: message.answer_animation(
            animation=BufferedInputFile(out, filename="meme.mp4"),
            caption=caption,
        ),
        lang=lang,
    )


@router.message(StateFilter(EditorStates.waiting_gif_text))
async def on_non_text_while_waiting_gif_text(
    message: Message,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Remind the user to send text (or a replacement GIF) while in text step."""
    await message.answer(t("editor.gif.need_text", lang))
