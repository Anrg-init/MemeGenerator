from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, normalize_language, t


class LanguageCallback(CallbackData, prefix="lang"):
    code: str
    source: str = "menu"


def language_keyboard(
    *,
    current_lang: str | None = None,
    source: str = "menu",
    show_cancel: bool = True,
) -> InlineKeyboardMarkup:
    """Build a 2-column language selector keyboard with flags and active checkmark."""
    selected = normalize_language(current_lang) if current_lang else None

    buttons = [
        InlineKeyboardButton(
            text=f"✓ {opt.label}" if selected == opt.code else opt.label,
            callback_data=LanguageCallback(code=opt.code, source=source).pack(),
        )
        for opt in SUPPORTED_LANGUAGES
    ]

    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    if show_cancel:
        cancel_lang = selected or DEFAULT_LANGUAGE
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("language.cancel_btn", cancel_lang),
                    callback_data=LanguageCallback(code="cancel", source=source).pack(),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)
