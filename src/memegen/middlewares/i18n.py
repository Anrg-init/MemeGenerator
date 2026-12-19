from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.i18n import DEFAULT_LANGUAGE, normalize_language
from memegen.repositories.users import get_user_language
from memegen.services.lang_cache import get_cached_language, set_cached_language


class I18nMiddleware(BaseMiddleware):
    """Inject the user's normalized UI language (`lang`) into every handler."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        lang = DEFAULT_LANGUAGE
        tg_user = data.get("event_from_user")
        if tg_user is not None:
            cached = get_cached_language(tg_user.id)
            if cached is not None:
                lang = cached
            else:
                session = data.get("session")
                if isinstance(session, AsyncSession):
                    db_lang = await get_user_language(session, tg_user.id)
                    lang = normalize_language(db_lang)
                    if db_lang is not None:
                        set_cached_language(tg_user.id, lang)

        data["lang"] = lang
        return await handler(event, data)
