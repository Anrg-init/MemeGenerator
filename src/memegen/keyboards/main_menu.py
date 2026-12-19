from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.i18n import DEFAULT_LANGUAGE, t


class MainMenuAction(StrEnum):
    IMAGE = "image"
    GIF = "gif"
    STICKER = "sticker"
    TEMPLATE = "template"


class MainMenuCallback(CallbackData, prefix="menu"):
    action: MainMenuAction


def main_menu_keyboard(lang: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Build the 4-button main menu shown on /start."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("menu.btn.image", lang),
                    callback_data=MainMenuCallback(action=MainMenuAction.IMAGE).pack(),
                ),
                InlineKeyboardButton(
                    text=t("menu.btn.gif", lang),
                    callback_data=MainMenuCallback(action=MainMenuAction.GIF).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("menu.btn.sticker", lang),
                    callback_data=MainMenuCallback(action=MainMenuAction.STICKER).pack(),
                ),
                InlineKeyboardButton(
                    text=t("menu.btn.template", lang),
                    callback_data=MainMenuCallback(action=MainMenuAction.TEMPLATE).pack(),
                ),
            ],
        ]
    )
