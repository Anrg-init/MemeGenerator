from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


class AdminAction(StrEnum):
    OVERVIEW = "overview"
    USERS = "users"
    LOGS = "logs"
    ERRORS = "errors"


class AdminCallback(CallbackData, prefix="adm"):
    action: AdminAction


def admin_dashboard_keyboard(active: AdminAction = AdminAction.OVERVIEW) -> InlineKeyboardMarkup:
    """Build the compact 2x2 admin dashboard navigation keyboard."""
    def _btn(label: str, action: AdminAction) -> InlineKeyboardButton:
        text = f"• {label} •" if active == action else label
        return InlineKeyboardButton(
            text=text,
            callback_data=AdminCallback(action=action).pack(),
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("📊 Overview", AdminAction.OVERVIEW),
                _btn("👥 Users", AdminAction.USERS),
            ],
            [
                _btn("📜 Logs", AdminAction.LOGS),
                _btn("⚠️ Errors", AdminAction.ERRORS),
            ],
        ]
    )
