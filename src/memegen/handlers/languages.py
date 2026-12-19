from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, BotCommandScopeChat, CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.handlers.start import build_welcome_text
from memegen.i18n import (
    DEFAULT_LANGUAGE,
    get_language_option,
    is_supported_language,
    normalize_language,
    t,
)
from memegen.keyboards import (
    LanguageCallback,
    language_keyboard,
    main_menu_keyboard,
    onboarding_keyboard,
)
from memegen.repositories.users import set_user_language
from memegen.services.lang_cache import set_cached_language

logger = logging.getLogger(__name__)

router = Router(name="languages")


def build_commands_for_lang(lang: str) -> list[BotCommand]:
    """Build localized Telegram sidebar commands for a given locale."""
    return [
        BotCommand(command="start", description=t("cmd.start", lang)),
        BotCommand(command="templates", description=t("cmd.templates", lang)),
        BotCommand(command="collections", description=t("cmd.collections", lang)),
        BotCommand(command="languages", description=t("cmd.languages", lang)),
        BotCommand(command="help", description=t("cmd.help", lang)),
        BotCommand(command="cancel", description=t("cmd.cancel", lang)),
    ]


async def update_chat_commands_for_user(
    bot: Bot,
    chat_id: int,
    lang: str,
) -> None:
    """Best-effort update of the chat's `/` command sidebar to the user's language."""
    try:
        await bot.set_my_commands(
            build_commands_for_lang(lang),
            scope=BotCommandScopeChat(chat_id=chat_id),
        )
    except Exception:
        logger.debug("Could not set chat-scoped commands for chat_id=%s", chat_id)


@router.message(Command("languages", "language"))
async def cmd_languages(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Show the language selector keyboard anytime from the sidebar or command."""
    await state.clear()
    await message.answer(
        t("language.choose", lang),
        reply_markup=language_keyboard(
            current_lang=lang,
            source="menu",
            show_cancel=True,
        ),
    )


@router.callback_query(LanguageCallback.filter(F.code == "cancel"))
async def on_language_cancel(
    callback: CallbackQuery,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Cancel changing language."""
    await state.clear()
    await callback.answer()
    if callback.message is not None:
        text = t("language.cancelled", lang)
        try:
            await callback.message.edit_text(text)
        except TelegramBadRequest:
            await callback.message.answer(text)


@router.callback_query(LanguageCallback.filter())
async def on_language_selected(
    callback: CallbackQuery,
    callback_data: LanguageCallback,
    bot: Bot,
    session: AsyncSession,
    state: FSMContext,
) -> None:
    """Persist the chosen language, update sidebar commands, and open main menu."""
    if callback.from_user is None:
        await callback.answer()
        return

    code = (
        normalize_language(callback_data.code)
        if is_supported_language(callback_data.code)
        else DEFAULT_LANGUAGE
    )
    await state.clear()
    await set_user_language(
        session=session,
        telegram_id=callback.from_user.id,
        language=code,
        username=callback.from_user.username,
    )
    set_cached_language(callback.from_user.id, code)
    await update_chat_commands_for_user(bot, callback.from_user.id, code)

    option = get_language_option(code)
    await callback.answer(t("language.updated", code, language=option.label))

    if callback.message is None:
        return

    if callback_data.source == "start":
        text = await build_welcome_text(bot, callback.from_user.first_name, code)
        kb = onboarding_keyboard(lang=code)
    else:
        text = (
            f"{t('language.updated', code, language=option.label)}\n\n"
            f"{t('menu.choose', code)}"
        )
        kb = main_menu_keyboard(lang=code)
    try:
        await callback.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=kb)
