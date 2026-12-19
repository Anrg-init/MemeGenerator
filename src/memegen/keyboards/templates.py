from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.i18n import DEFAULT_LANGUAGE, t


class TemplateAction(StrEnum):
    BROWSE = "browse"
    PREV = "prev"
    NEXT = "next"
    RANDOM = "rand"
    USE = "use"
    FAVORITE = "fav"
    BACK = "back"


class TemplateCallback(CallbackData, prefix="tpl"):
    action: TemplateAction
    kind: str = ""
    template_id: int = 0


def template_type_keyboard(lang: str = DEFAULT_LANGUAGE) -> InlineKeyboardMarkup:
    """Build the Image vs GIF template category picker."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("templates.btn.images", lang),
                    callback_data=TemplateCallback(
                        action=TemplateAction.BROWSE,
                        kind="image",
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=t("templates.btn.gifs", lang),
                    callback_data=TemplateCallback(
                        action=TemplateAction.BROWSE,
                        kind="gif",
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("templates.btn.back_menu", lang),
                    callback_data=TemplateCallback(
                        action=TemplateAction.BACK,
                        kind="menu",
                    ).pack(),
                ),
            ],
        ]
    )


def template_browser_keyboard(
    *,
    kind: str,
    template_id: int,
    step: int = 1,
    is_favorite: bool = False,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build the compact swipe + Use this + Favorite keyboard for template browsing."""
    other_kind = "gif" if kind == "image" else "image"
    switch_label = (
        t("templates.btn.switch_gifs", lang)
        if other_kind == "gif"
        else t("templates.btn.switch_images", lang)
    )
    fav_label = (
        t("templates.btn.favorited", lang)
        if is_favorite
        else t("templates.btn.favorite", lang)
    )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="◀️",
                    callback_data=TemplateCallback(
                        action=TemplateAction.PREV,
                        kind=kind,
                        template_id=template_id,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=f"🎲 {max(1, step)}/∞",
                    callback_data=TemplateCallback(
                        action=TemplateAction.RANDOM,
                        kind=kind,
                        template_id=template_id,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="▶️",
                    callback_data=TemplateCallback(
                        action=TemplateAction.NEXT,
                        kind=kind,
                        template_id=template_id,
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("templates.btn.use_this", lang),
                    callback_data=TemplateCallback(
                        action=TemplateAction.USE,
                        kind=kind,
                        template_id=template_id,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=fav_label,
                    callback_data=TemplateCallback(
                        action=TemplateAction.FAVORITE,
                        kind=kind,
                        template_id=template_id,
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=switch_label,
                    callback_data=TemplateCallback(
                        action=TemplateAction.BROWSE,
                        kind=other_kind,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=t("templates.btn.types", lang),
                    callback_data=TemplateCallback(
                        action=TemplateAction.BACK,
                        kind="types",
                    ).pack(),
                ),
            ],
        ]
    )
