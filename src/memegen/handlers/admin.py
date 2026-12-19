from __future__ import annotations

import html
import logging
from datetime import datetime, timezone

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.keyboards import AdminAction, AdminCallback, admin_dashboard_keyboard
from memegen.repositories.stats import get_bot_stats, list_recent_users
from memegen.services.log_buffer import get_log_summary, get_recent_logs

router = Router(name="admin")

_MAX_LOG_CHARS = 3400


def _is_admin(telegram_id: int | None) -> bool:
    return telegram_id is not None and telegram_id in settings.admin_ids


def _format_uptime(seconds: int) -> str:
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    if hours > 0:
        return f"{hours}h {mins}m"
    if mins > 0:
        return f"{mins}m {secs}s"
    return f"{secs}s"


def _format_age(dt: datetime) -> str:
    now = datetime.now(timezone.utc)
    target = dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    secs = max(0, int((now - target).total_seconds()))
    if secs < 60:
        return f"{secs}s ago"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    return f"{secs // 86400}d ago"


async def _render_overview(session: AsyncSession) -> str:
    stats = await get_bot_stats(session)
    log_sum = get_log_summary()

    img_total = stats.memes_by_kind.get("image", 0)
    gif_total = stats.memes_by_kind.get("gif", 0)
    stk_total = stats.memes_by_kind.get("sticker", 0)

    img_24h = stats.memes_24h_by_kind.get("image", 0)
    gif_24h = stats.memes_24h_by_kind.get("gif", 0)
    stk_24h = stats.memes_24h_by_kind.get("sticker", 0)

    tpl_img = stats.active_templates_by_kind.get("image", 0)
    tpl_gif = stats.active_templates_by_kind.get("gif", 0)

    if stats.language_counts:
        lang_lines = ", ".join(
            f"{html.escape(code or 'unset')}: {cnt}"
            for code, cnt in stats.language_counts[:8]
        )
    else:
        lang_lines = "none"

    return (
        "<b>📊 Bot Stats (Admin)</b>\n\n"
        "<b>👥 Users</b>\n"
        f"• Total: <b>{stats.total_users}</b>\n"
        f"• Active 24h / 7d: <b>{stats.active_24h}</b> / <b>{stats.active_7d}</b>\n"
        f"• New 24h / 7d: <b>{stats.new_24h}</b> / <b>{stats.new_7d}</b>\n"
        f"• Languages: {lang_lines}\n\n"
        "<b>🎨 Memes Created</b>\n"
        f"• Total: <b>{stats.total_memes}</b> (24h: <b>{stats.memes_24h}</b>, 7d: <b>{stats.memes_7d}</b>)\n"
        f"• By type (total): 🖼 {img_total} • 🎞 {gif_total} • 😀 {stk_total}\n"
        f"• By type (24h): 🖼 {img_24h} • 🎞 {gif_24h} • 😀 {stk_24h}\n"
        f"• Favorited (inline): <b>{stats.favorite_memes}</b>\n\n"
        "<b>📚 Library</b>\n"
        f"• Collections: <b>{stats.total_collections}</b> ({stats.total_collection_items} saved items)\n"
        f"• Active templates: 🖼 {tpl_img} • 🎞 {tpl_gif}\n\n"
        "<b>🩺 Runtime</b>\n"
        f"• Uptime: <b>{_format_uptime(log_sum.uptime_seconds)}</b>\n"
        f"• Warnings / Errors: <b>{log_sum.warning_count}</b> / <b>{log_sum.error_count}</b> "
        f"(buffered: {log_sum.buffered_count})"
    )


async def _render_recent_users(session: AsyncSession) -> str:
    users = await list_recent_users(session, limit=10)
    if not users:
        return "<b>👥 Recent Users</b>\n\nNo users registered yet."

    lines = ["<b>👥 Recent Active Users (Top 10)</b>\n"]
    for idx, u in enumerate(users, start=1):
        handle = f"@{html.escape(u.username)}" if u.username else f"<code>{u.telegram_id}</code>"
        lang = html.escape(u.language or "unset")
        lines.append(
            f"{idx}. {handle} • lang: <b>{lang}</b> • "
            f"memes: <b>{u.meme_count}</b> (⭐ {u.favorite_count}) • {_format_age(u.last_seen_at)}"
        )
    return "\n".join(lines)


def _render_logs_text(*, errors_only: bool = False, limit: int = 25) -> str:
    min_level = logging.WARNING if errors_only else logging.INFO
    title = "⚠️ Recent Warnings & Errors" if errors_only else "📜 Recent Runtime Logs"
    entries = get_recent_logs(limit=limit, min_level=min_level)
    if not entries:
        empty_msg = (
            "No warnings or errors recorded since startup."
            if errors_only
            else "No log entries buffered yet."
        )
        return f"<b>{title}</b>\n\n{empty_msg}"

    joined = "\n".join(entries)
    if len(joined) > _MAX_LOG_CHARS:
        joined = "...(truncated)\n" + joined[-_MAX_LOG_CHARS:]
    return f"<b>{title}</b>\n\n<pre>{html.escape(joined)}</pre>"


@router.message(Command("stats"))
async def cmd_stats(message: Message, session: AsyncSession) -> None:
    """Show the admin-only bot stats dashboard."""
    if message.from_user is None or not _is_admin(message.from_user.id):
        return

    text = await _render_overview(session)
    await message.answer(
        text,
        reply_markup=admin_dashboard_keyboard(AdminAction.OVERVIEW),
    )


@router.message(Command("logs"))
async def cmd_logs(message: Message) -> None:
    """Show recent runtime logs or export them as a .txt file (admin-only)."""
    if message.from_user is None or not _is_admin(message.from_user.id):
        return

    parts = (message.text or "").split(maxsplit=1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""

    if arg == "file":
        lines = get_recent_logs(limit=250, min_level=logging.INFO)
        content = "\n".join(lines) if lines else "No log entries buffered yet."
        await message.answer_document(
            document=BufferedInputFile(
                content.encode("utf-8"),
                filename="memegen_logs.txt",
            )
        )
        return

    errors_only = arg in {"err", "error", "errors", "warn"}
    limit = 25
    if arg.isdigit():
        limit = max(1, min(100, int(arg)))

    await message.answer(
        _render_logs_text(errors_only=errors_only, limit=limit),
        reply_markup=admin_dashboard_keyboard(
            AdminAction.ERRORS if errors_only else AdminAction.LOGS
        ),
    )


@router.callback_query(AdminCallback.filter())
async def on_admin_dashboard(
    callback: CallbackQuery,
    callback_data: AdminCallback,
    session: AsyncSession,
) -> None:
    """Switch tabs / refresh the admin stats & logs dashboard."""
    if callback.from_user is None or not _is_admin(callback.from_user.id):
        await callback.answer()
        return

    action = callback_data.action
    if action == AdminAction.OVERVIEW:
        text = await _render_overview(session)
    elif action == AdminAction.USERS:
        text = await _render_recent_users(session)
    elif action == AdminAction.LOGS:
        text = _render_logs_text(errors_only=False)
    else:
        text = _render_logs_text(errors_only=True)

    await callback.answer()
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                text,
                reply_markup=admin_dashboard_keyboard(action),
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                await callback.message.answer(
                    text,
                    reply_markup=admin_dashboard_keyboard(action),
                )
