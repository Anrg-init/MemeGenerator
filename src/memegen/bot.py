from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramRetryAfter
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, MenuButtonCommands

from memegen.config import settings
from memegen.db.session import check_db_connection, dispose_engine
from memegen.handlers import root_router
from memegen.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, t
from memegen.middlewares import DbSessionMiddleware, I18nMiddleware
from memegen.services.log_buffer import install_log_buffer

logger = logging.getLogger(__name__)


def _commands_for_lang(lang: str) -> list[BotCommand]:
    return [
        BotCommand(command="start", description=t("cmd.start", lang)),
        BotCommand(command="templates", description=t("cmd.templates", lang)),
        BotCommand(command="collections", description=t("cmd.collections", lang)),
        BotCommand(command="languages", description=t("cmd.languages", lang)),
        BotCommand(command="cancel", description=t("cmd.cancel", lang)),
    ]


BOT_COMMANDS: tuple[BotCommand, ...] = tuple(_commands_for_lang(DEFAULT_LANGUAGE))


async def _sync_localized_field(
    *,
    label: str,
    desired: str,
    language_code: str | None,
    getter: Callable[..., Awaitable[object]],
    setter: Callable[..., Awaitable[object]],
    attr: str,
) -> None:
    """Update a single Telegram bot profile field only when it differs from `desired`."""
    try:
        current = await getter(language_code=language_code)
        if getattr(current, attr, None) == desired:
            return
    except Exception:
        pass

    for attempt in range(2):
        try:
            await setter(desired, language_code=language_code)
            await asyncio.sleep(0.05)
            return
        except TelegramRetryAfter as exc:
            if attempt == 0:
                await asyncio.sleep(min(float(exc.retry_after) + 0.5, 15.0))
            else:
                logger.warning(
                    "Rate-limited updating %s for %s",
                    label,
                    language_code or "default",
                )
        except Exception as exc:
            logger.debug(
                "Skipping %s registration for %s: %s",
                label,
                language_code or "default",
                exc,
            )
            return


async def _configure_bot_metadata(bot: Bot, locale_code: str, tg_code: str | None) -> None:
    """Register localized name, short description (About), and description."""
    fields: tuple[
        tuple[str, str, Callable[..., Awaitable[object]], Callable[..., Awaitable[object]], str],
        ...,
    ] = (
        ("name", t("bot.name", locale_code), bot.get_my_name, bot.set_my_name, "name"),
        (
            "short_description",
            t("bot.short_description", locale_code),
            bot.get_my_short_description,
            bot.set_my_short_description,
            "short_description",
        ),
        (
            "description",
            t("bot.description", locale_code),
            bot.get_my_description,
            bot.set_my_description,
            "description",
        ),
    )
    for label, desired, getter, setter, attr in fields:
        await _sync_localized_field(
            label=label,
            desired=desired,
            language_code=tg_code,
            getter=getter,
            setter=setter,
            attr=attr,
        )


async def configure_bot_ui(bot: Bot) -> None:
    """Register localized sidebar commands, menu button, and bot profile metadata."""
    await bot.set_my_commands(list(BOT_COMMANDS))
    await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    await _configure_bot_metadata(bot, DEFAULT_LANGUAGE, None)

    seen_tg_codes: set[str] = {DEFAULT_LANGUAGE}
    for opt in SUPPORTED_LANGUAGES:
        if opt.telegram_code in seen_tg_codes:
            continue
        seen_tg_codes.add(opt.telegram_code)
        try:
            await bot.set_my_commands(
                _commands_for_lang(opt.code),
                language_code=opt.telegram_code,
            )
        except Exception:
            logger.debug("Skipping global command registration for %s", opt.telegram_code)
        await _configure_bot_metadata(bot, opt.code, opt.telegram_code)


def create_bot() -> Bot:
    """Build the Bot instance from configured settings."""
    token = settings.bot_token.strip()
    if not token:
        raise ValueError("BOT_TOKEN is not configured. Set it in .env.")
    return Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher() -> Dispatcher:
    """Build the Dispatcher with middlewares and routers registered."""
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.outer_middleware(DbSessionMiddleware())
    dp.update.outer_middleware(I18nMiddleware())
    dp.include_router(root_router)
    return dp


async def run_bot() -> None:
    """Verify database connectivity and run long polling until stopped."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    install_log_buffer()

    await check_db_connection()
    logger.info("Database connection verified.")

    bot = create_bot()
    dp = create_dispatcher()

    try:
        me = await bot.get_me()
        await configure_bot_ui(bot)
        logger.info("Starting polling as @%s (id=%s)", me.username, me.id)
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await dispose_engine()
        logger.info("Bot stopped and database engine disposed.")
