from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.i18n import DEFAULT_LANGUAGE, t


class StartMenuAction(StrEnum):
    CREATE = "create"
    TUTORIAL = "tutorial"


class StartMenuCallback(CallbackData, prefix="startmenu"):
    action: StartMenuAction


class MainMenuAction(StrEnum):
    IMAGE = "image"
    GIF = "gif"
    STICKER = "sticker"
    TEMPLATE = "template"
    TUTORIAL = "tutorial"


class MainMenuCallback(CallbackData, prefix="menu"):
    action: MainMenuAction


def onboarding_keyboard(lang: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Build the 2-button onboarding choice shown to new users after /start."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("start.btn.create_meme", lang),
                    callback_data=StartMenuCallback(action=StartMenuAction.CREATE).pack(),
                ),
                InlineKeyboardButton(
                    text=t("start.btn.watch_tutorial", lang),
                    callback_data=StartMenuCallback(action=StartMenuAction.TUTORIAL).pack(),
                ),
            ]
        ]
    )


def tutorial_after_keyboard(lang: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Build the Create Meme button shown beneath the tutorial video."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("start.btn.create_meme", lang),
                    callback_data=StartMenuCallback(action=StartMenuAction.CREATE).pack(),
                ),
            ]
        ]
    )


def main_menu_keyboard(lang: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Build the 5-button main menu shown on /start."""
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
            [
                InlineKeyboardButton(
                    text=t("start.btn.watch_tutorial", lang),
                    callback_data=MainMenuCallback(action=MainMenuAction.TUTORIAL).pack(),
                ),
            ],
        ]
    )
