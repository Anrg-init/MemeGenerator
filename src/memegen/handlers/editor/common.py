from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from io import BytesIO
from pathlib import Path

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.keyboards import meme_actions_keyboard
from memegen.repositories.memes import create_meme
from memegen.repositories.users import upsert_user
from memegen.services.media import MediaValidationError, parse_meme_text

logger = logging.getLogger(__name__)

router = Router(name="editor_common")

TEXT_PROMPT_MSG = t("editor.text_prompt", DEFAULT_LANGUAGE)


def get_text_prompt(lang: str = DEFAULT_LANGUAGE) -> str:
    """Return the localized text entry prompt."""
    return t("editor.text_prompt", lang)


async def meme_caption(bot: Bot, lang: str = DEFAULT_LANGUAGE) -> str:
    """Build the short caption explaining Favorites and inline usage."""
    try:
        me = await bot.me()
        bot_ref = (
            f"@{me.username}"
            if getattr(me, "username", None)
            else t("editor.caption_bot_fallback", lang)
        )
    except Exception:
        bot_ref = t("editor.caption_bot_fallback", lang)
    return t("editor.caption", lang, bot_ref=bot_ref)


_MIME_TO_EXT: dict[str, str] = {
    "image/gif": ".gif",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "video/x-m4v": ".m4v",
    "video/3gpp": ".3gp",
    "video/mp4": ".mp4",
}

_VALID_VIDEO_EXTS = frozenset(_MIME_TO_EXT.values())


def resolve_video_ext(mime_type: str | None, file_name: str | None) -> str:
    """Infer video/animation file extension from MIME type or filename."""
    normalized_mime = (mime_type or "").strip().lower()
    if normalized_mime in _MIME_TO_EXT:
        return _MIME_TO_EXT[normalized_mime]
    suffix = Path(file_name or "").suffix.lower()
    if suffix in _VALID_VIDEO_EXTS:
        return suffix
    return ".mp4"


def extract_sent_file_id(sent: Message, kind: str) -> str | None:
    """Extract Telegram's cached file_id from a sent photo, animation, or sticker reply."""
    if kind == "image":
        return sent.photo[-1].file_id if sent.photo else None
    if kind == "gif":
        if sent.animation:
            return sent.animation.file_id
        if sent.document:
            return sent.document.file_id
    if kind == "sticker":
        return sent.sticker.file_id if sent.sticker else None
    return None


async def process_meme_text(
    message: Message,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
    *,
    kind: str,
    max_bytes: int,
    retry_state: State,
    retry_label: str,
    render_fn: Callable[[bytes, str, dict[str, object]], Awaitable[bytes]],
    send_fn: Callable[[bytes, str], Awaitable[Message]],
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Shared download -> render -> send -> persist -> attach buttons pipeline."""
    if message.from_user is None or message.text is None:
        return

    media_label = t(f"editor.label.{kind}", lang)
    if media_label == f"editor.label.{kind}":
        media_label = retry_label

    try:
        parse_meme_text(message.text)
    except MediaValidationError as exc:
        await message.answer(t("editor.text_error", lang, error=str(exc)))
        return

    data = await state.get_data()
    source_file_id = data.get("source_file_id")
    if not isinstance(source_file_id, str) or not source_file_id:
        await state.clear()
        await message.answer(
            t("editor.session_expired", lang, media_label=media_label)
        )
        return

    loading_msg: Message | None = None
    try:
        loading_msg = await message.answer(t("editor.generating", lang))
    except Exception:
        loading_msg = None

    async def _clear_loading() -> None:
        nonlocal loading_msg
        if loading_msg is not None:
            msg_to_delete = loading_msg
            loading_msg = None
            try:
                await msg_to_delete.delete()
            except Exception:
                pass

    buffer = BytesIO()
    try:
        await bot.download(source_file_id, destination=buffer)
        raw_bytes = buffer.getvalue()
    except Exception:
        await _clear_loading()
        logger.exception("Failed to download %s media", kind)
        await message.answer(
            t("editor.download_error", lang, media_label=media_label)
        )
        return
    finally:
        buffer.close()

    try:
        if len(raw_bytes) > max_bytes:
            raise MediaValidationError(
                t(
                    "editor.too_large_generic",
                    lang,
                    media_label_cap=media_label.capitalize(),
                    max_mb=max_bytes // (1024 * 1024),
                )
            )
        rendered_bytes = await render_fn(raw_bytes, message.text, data)
    except MediaValidationError as exc:
        await _clear_loading()
        await state.set_state(retry_state)
        await message.answer(
            t(
                "editor.invalid_media_retry",
                lang,
                error=str(exc),
                media_label=media_label,
            )
        )
        return
    except RuntimeError as exc:
        await _clear_loading()
        logger.error("Server dependency missing during %s rendering: %s", kind, exc)
        await state.clear()
        await message.answer(
            t(
                "editor.server_unavailable",
                lang,
                media_label_upper=media_label.upper(),
            )
        )
        return
    except Exception:
        await _clear_loading()
        logger.exception("Failed to render %s meme", kind)
        await message.answer(
            t("editor.render_error", lang, media_label=media_label)
        )
        return
    finally:
        del raw_bytes

    caption = await meme_caption(bot, lang=lang)
    try:
        sent = await send_fn(rendered_bytes, caption)
    finally:
        await _clear_loading()
    final_file_id = extract_sent_file_id(sent, kind)
    if final_file_id:
        user = await upsert_user(
            session=session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
        )
        meme = await create_meme(
            session=session,
            user_id=user.id,
            kind=kind,
            file_id=final_file_id,
        )
        try:
            await sent.edit_reply_markup(
                reply_markup=meme_actions_keyboard(
                    meme.id,
                    is_favorite=meme.is_favorite,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            logger.warning("Could not attach action buttons for meme_id=%s", meme.id)

    await state.clear()


@router.message(Command("cancel"))
async def cmd_cancel(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Cancel any active editor flow."""
    current = await state.get_state()
    await state.clear()
    if current is None:
        await message.answer(t("editor.nothing_to_cancel", lang))
    else:
        await message.answer(t("editor.cancelled", lang))
