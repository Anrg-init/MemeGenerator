from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.i18n import DEFAULT_LANGUAGE, normalize_language, t
from memegen.keyboards import (
    StartMenuAction,
    StartMenuCallback,
    language_keyboard,
    main_menu_keyboard,
    tutorial_after_keyboard,
)
from memegen.repositories.users import upsert_user
from memegen.services.lang_cache import set_cached_language

logger = logging.getLogger(__name__)

router = Router(name="start")

_DEFAULT_BOT_REF = "@MemeGenerateBot"


async def resolve_bot_ref(bot: Bot | None) -> str:
    """Resolve @BotUsername from Bot.me(), falling back to @MemeGenerateBot."""
    if bot is None:
        return _DEFAULT_BOT_REF
    try:
        me = await bot.me()
        username = getattr(me, "username", None)
        return f"@{username}" if username else _DEFAULT_BOT_REF
    except Exception:
        return _DEFAULT_BOT_REF


async def build_welcome_text(
    bot: Bot | None,
    first_name: str | None,
    lang: str,
) -> str:
    """Render the localized MemeGenerate welcome + inline tip message."""
    safe_name = html.escape(first_name or "there")
    bot_ref = await resolve_bot_ref(bot)
    return t("start.welcome", lang, name=safe_name, bot_ref=bot_ref)


async def _send_tutorial(
    message: Message,
    bot: Bot | None,
    lang: str,
) -> None:
    """Send the cached Telegram tutorial video (or a clean fallback with Create Meme)."""
    bot_ref = await resolve_bot_ref(bot)
    file_id = settings.tutorial_video_file_id.strip()
    kb = tutorial_after_keyboard(lang=lang)

    if file_id:
        try:
            await message.answer_video(
                video=file_id,
                caption=t("tutorial.caption", lang, bot_ref=bot_ref),
                supports_streaming=True,
                reply_markup=kb,
            )
            return
        except TelegramBadRequest as exc:
            logger.warning("Failed to send tutorial video (file_id=%s): %s", file_id[:16], exc)
        except Exception:
            logger.exception("Unexpected error sending tutorial video.")

    await message.answer(
        t("tutorial.unavailable", lang),
        reply_markup=kb,
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    session: AsyncSession,
    state: FSMContext,
    bot: Bot | None = None,
) -> None:
    """Register/update user; ask language on first /start, else open main menu."""
    if message.from_user is None:
        return

    await state.clear()
    user = await upsert_user(
        session=session,
        telegram_id=message.from_user.id,
        username=message.from_user.username,
    )

    if user.language is None:
        await message.answer(
            t("language.choose", DEFAULT_LANGUAGE),
            reply_markup=language_keyboard(
                current_lang=None,
                source="start",
                show_cancel=False,
            ),
        )
        return

    lang = normalize_language(user.language)
    set_cached_language(message.from_user.id, lang)

    welcome = await build_welcome_text(bot, message.from_user.first_name, lang)
    await message.answer(
        welcome,
        reply_markup=main_menu_keyboard(lang=lang),
    )


@router.message(Command("help", "tutorial"))
async def cmd_tutorial(
    message: Message,
    state: FSMContext,
    bot: Bot | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send the tutorial video anytime on /help or /tutorial."""
    await state.clear()
    await _send_tutorial(message, bot, lang)


@router.callback_query(StartMenuCallback.filter(F.action == StartMenuAction.CREATE))
async def on_start_create_meme(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Open the 4-button Main Menu from onboarding or after watching the tutorial."""
    await state.clear()
    await callback.answer()
    if callback.message is None:
        return

    first_name = callback.from_user.first_name if callback.from_user else None
    welcome = await build_welcome_text(bot, first_name, lang)
    kb = main_menu_keyboard(lang=lang)

    if getattr(callback.message, "video", None) is not None:
        await callback.message.answer(welcome, reply_markup=kb)
        return

    try:
        await callback.message.edit_text(welcome, reply_markup=kb)
    except TelegramBadRequest:
        await callback.message.answer(welcome, reply_markup=kb)


@router.callback_query(StartMenuCallback.filter(F.action == StartMenuAction.TUTORIAL))
async def on_start_watch_tutorial(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send the tutorial video when a new user taps Watch Tutorial."""
    await state.clear()
    await callback.answer()
    if callback.message is not None:
        await _send_tutorial(callback.message, bot, lang)
