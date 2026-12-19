from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from memegen.db.models import Collection
from memegen.i18n import DEFAULT_LANGUAGE, t


class CollectionAction(StrEnum):
    PICK_TOGGLE = "pick"
    NEW = "new"
    BACK_TO_MEME = "back"
    VIEW = "view"
    PAGE = "page"
    DELETE = "del"
    CONFIRM_DELETE = "cdel"
    BACK_TO_LIST = "list"


class CollectionCallback(CallbackData, prefix="col"):
    action: CollectionAction
    collection_id: int = 0
    meme_id: int = 0
    offset: int = 0


def _chunk_buttons(
    buttons: list[InlineKeyboardButton],
    size: int = 2,
) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + size] for i in range(0, len(buttons), size)]


def collection_picker_keyboard(
    meme_id: int,
    collections: Sequence[Collection],
    member_ids: set[int],
    *,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build the collection picker keyboard shown below a meme."""
    item_buttons = [
        InlineKeyboardButton(
            text=f"{'✅' if c.id in member_ids else '📁'} {c.name}",
            callback_data=CollectionCallback(
                action=CollectionAction.PICK_TOGGLE,
                collection_id=c.id,
                meme_id=meme_id,
            ).pack(),
        )
        for c in collections
    ]
    rows = _chunk_buttons(item_buttons, size=2)
    create_label = (
        t("collections.btn.new", lang)
        if collections
        else t("collections.btn.create", lang)
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=create_label,
                callback_data=CollectionCallback(
                    action=CollectionAction.NEW,
                    meme_id=meme_id,
                ).pack(),
            ),
            InlineKeyboardButton(
                text=t("collections.btn.back", lang),
                callback_data=CollectionCallback(
                    action=CollectionAction.BACK_TO_MEME,
                    meme_id=meme_id,
                ).pack(),
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def collections_list_keyboard(
    collections: Sequence[Collection],
    *,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build the /collections overview keyboard."""
    item_buttons = [
        InlineKeyboardButton(
            text=f"📁 {c.name}",
            callback_data=CollectionCallback(
                action=CollectionAction.VIEW,
                collection_id=c.id,
            ).pack(),
        )
        for c in collections
    ]
    rows = _chunk_buttons(item_buttons, size=2)
    rows.append(
        [
            InlineKeyboardButton(
                text=t("collections.btn.create", lang),
                callback_data=CollectionCallback(action=CollectionAction.NEW).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def collection_detail_keyboard(
    collection_id: int,
    *,
    offset: int = 0,
    has_more: bool = False,
    page_size: int = 5,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build pagination and management buttons for viewing one collection."""
    rows: list[list[InlineKeyboardButton]] = []
    nav_row: list[InlineKeyboardButton] = []
    if offset > 0:
        nav_row.append(
            InlineKeyboardButton(
                text=t("collections.btn.prev", lang),
                callback_data=CollectionCallback(
                    action=CollectionAction.PAGE,
                    collection_id=collection_id,
                    offset=max(0, offset - page_size),
                ).pack(),
            )
        )
    if has_more:
        nav_row.append(
            InlineKeyboardButton(
                text=t("collections.btn.next", lang),
                callback_data=CollectionCallback(
                    action=CollectionAction.PAGE,
                    collection_id=collection_id,
                    offset=offset + page_size,
                ).pack(),
            )
        )
    if nav_row:
        rows.append(nav_row)

    rows.append(
        [
            InlineKeyboardButton(
                text=t("collections.btn.delete", lang),
                callback_data=CollectionCallback(
                    action=CollectionAction.DELETE,
                    collection_id=collection_id,
                ).pack(),
            ),
            InlineKeyboardButton(
                text=t("collections.btn.all", lang),
                callback_data=CollectionCallback(
                    action=CollectionAction.BACK_TO_LIST,
                ).pack(),
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def collection_confirm_delete_keyboard(
    collection_id: int,
    *,
    lang: str = DEFAULT_LANGUAGE,
) -> InlineKeyboardMarkup:
    """Build confirmation buttons before deleting a collection."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("collections.btn.confirm_delete", lang),
                    callback_data=CollectionCallback(
                        action=CollectionAction.CONFIRM_DELETE,
                        collection_id=collection_id,
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=t("collections.btn.cancel", lang),
                    callback_data=CollectionCallback(
                        action=CollectionAction.BACK_TO_LIST,
                    ).pack(),
                ),
            ]
        ]
    )
