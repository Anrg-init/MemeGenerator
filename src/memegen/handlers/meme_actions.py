from __future__ import annotations

import logging
from io import BytesIO

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.keyboards.meme_actions import (
    MemeAction,
    MemeActionCallback,
    meme_actions_keyboard,
)
from memegen.repositories.memes import get_user_meme, toggle_meme_favorite
from memegen.repositories.users import upsert_user
from memegen.services.inline_cache import invalidate_inline_cache

logger = logging.getLogger(__name__)

router = Router(name="meme_actions")

_DOWNLOAD_EXTENSIONS: dict[str, str] = {
    "image": "jpg",
    "gif": "mp4",
    "sticker": "webp",
}


def _detect_download_ext(data: bytes, kind: str) -> str:
    if kind == "sticker" and data.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    return _DOWNLOAD_EXTENSIONS.get(kind, "bin")


@router.callback_query(MemeActionCallback.filter(F.action == MemeAction.TOGGLE_FAVORITE))
async def on_toggle_favorite(
    callback: CallbackQuery,
    callback_data: MemeActionCallback,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Toggle the favorite flag for the user's own meme and update the button."""
    if callback.from_user is None:
        await callback.answer()
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    new_favorite = await toggle_meme_favorite(
        session=session,
        meme_id=callback_data.meme_id,
        user_id=user.id,
    )
    if new_favorite is None:
        await callback.answer(t("meme.not_found", lang), show_alert=True)
        return

    invalidate_inline_cache(callback.from_user.id)

    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=meme_actions_keyboard(
                    callback_data.meme_id,
                    is_favorite=new_favorite,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            pass

    await callback.answer(
        t("meme.favorite_saved", lang)
        if new_favorite
        else t("meme.favorite_removed", lang)
    )


@router.callback_query(MemeActionCallback.filter(F.action == MemeAction.DOWNLOAD))
async def on_download_meme(
    callback: CallbackQuery,
    callback_data: MemeActionCallback,
    bot: Bot,
    session: AsyncSession,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send the owned meme as a downloadable document file."""
    if callback.from_user is None or callback.message is None:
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

    await callback.answer(t("meme.download_sending", lang))

    buffer = BytesIO()
    try:
        await bot.download(meme.file_id, destination=buffer)
        raw_bytes = buffer.getvalue()
        ext = _detect_download_ext(raw_bytes, meme.kind)
        await callback.message.answer_document(
            document=BufferedInputFile(
                raw_bytes,
                filename=f"meme_{meme.id}.{ext}",
            )
        )
    except Exception:
        logger.exception("Failed to send meme download for meme_id=%s", meme.id)
        await callback.message.answer(t("meme.download_error", lang))
    finally:
        buffer.close()
