from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.i18n import DEFAULT_LANGUAGE, t


class MemeAction(StrEnum):
    TOGGLE_FAVORITE = "fav"
    DOWNLOAD = "dl"
    ADD_TO_COLLECTION = "col"


class MemeActionCallback(CallbackData, prefix="meme"):
    action: MemeAction
    meme_id: int


def meme_actions_keyboard(
    meme_id: int,
    *,
    is_favorite: bool = False,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build inline action buttons shown beneath a generated meme."""
    fav_label = (
        t("meme.btn.saved_favorite", lang)
        if is_favorite
        else t("meme.btn.save_favorite", lang)
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=fav_label,
                    callback_data=MemeActionCallback(
                        action=MemeAction.TOGGLE_FAVORITE,
                        meme_id=meme_id,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=t("meme.btn.download", lang),
                    callback_data=MemeActionCallback(
                        action=MemeAction.DOWNLOAD,
                        meme_id=meme_id,
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("meme.btn.add_collection", lang),
                    callback_data=MemeActionCallback(
                        action=MemeAction.ADD_TO_COLLECTION,
                        meme_id=meme_id,
                    ).pack(),
                ),
            ],
        ]
    )
