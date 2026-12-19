from __future__ import annotations

import html

from aiogram import Bot, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, normalize_language, t
from memegen.keyboards import language_keyboard, main_menu_keyboard
from memegen.repositories.users import upsert_user
from memegen.services.lang_cache import set_cached_language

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
