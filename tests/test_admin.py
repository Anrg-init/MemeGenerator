from __future__ import annotations

import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from memegen.config import parse_admin_ids
from memegen.handlers.admin import cmd_logs, cmd_stats, on_admin_dashboard
from memegen.keyboards import AdminAction, AdminCallback
from memegen.repositories.stats import BotStats, RecentUserRow
from memegen.services.log_buffer import (
    clear_log_buffer,
    get_log_summary,
    get_recent_logs,
    install_log_buffer,
)


def _sample_stats() -> BotStats:
    return BotStats(
        total_users=42,
        active_24h=12,
        active_7d=28,
        new_24h=5,
        new_7d=15,
        language_counts=[("en", 25), ("ru", 12), (None, 5)],
        total_memes=120,
        memes_24h=18,
        memes_7d=75,
        favorite_memes=44,
        memes_by_kind={"image": 70, "gif": 35, "sticker": 15},
        memes_24h_by_kind={"image": 10, "gif": 6, "sticker": 2},
        total_collections=9,
        total_collection_items=31,
        active_templates_by_kind={"image": 6, "gif": 11},
    )


def test_parse_admin_ids() -> None:
    assert parse_admin_ids("") == frozenset()
    assert parse_admin_ids(" 111, 222 , ,333 ") == frozenset({111, 222, 333})
    with pytest.raises(ValueError):
        parse_admin_ids("111,abc")


async def test_non_admin_and_empty_config_are_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("memegen.handlers.admin.settings.admin_telegram_ids", "")
    msg = MagicMock()
    msg.from_user = SimpleNamespace(id=999)
    msg.answer = AsyncMock()
    session = AsyncMock()

    await cmd_stats(msg, session)
    await cmd_logs(msg)
    msg.answer.assert_not_awaited()

    monkeypatch.setattr("memegen.handlers.admin.settings.admin_telegram_ids", "100,200")
    await cmd_stats(msg, session)
    await cmd_logs(msg)
    msg.answer.assert_not_awaited()

    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=999)
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_text = AsyncMock()
    await on_admin_dashboard(cb, AdminCallback(action=AdminAction.USERS), session)
    cb.message.edit_text.assert_not_awaited()
    cb.answer.assert_awaited_once()


async def test_admin_stats_and_dashboard_tabs(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_log_buffer()
    handler = install_log_buffer()
    test_logger = logging.getLogger("memegen.test_admin")
    test_logger.setLevel(logging.INFO)
    test_logger.info("Bot polled cleanly")
    test_logger.warning("Slow FFmpeg <warn>")
    test_logger.error("Sample error")

    try:
        monkeypatch.setattr("memegen.handlers.admin.settings.admin_telegram_ids", "100")
        msg = MagicMock()
        msg.from_user = SimpleNamespace(id=100)
        msg.answer = AsyncMock()
        session = AsyncMock()

        with patch(
            "memegen.handlers.admin.get_bot_stats",
            new=AsyncMock(return_value=_sample_stats()),
        ):
            await cmd_stats(msg, session)

        msg.answer.assert_awaited_once()
        text = msg.answer.call_args.args[0]
        assert "Total: <b>42</b>" in text
        assert "🖼 70 • 🎞 35 • 😀 15" in text
        assert "Warnings / Errors: <b>1</b> / <b>1</b>" in text

        cb = MagicMock()
        cb.from_user = SimpleNamespace(id=100)
        cb.answer = AsyncMock()
        cb.message = MagicMock()
        cb.message.edit_text = AsyncMock()

        recent = [
            RecentUserRow(
                telegram_id=555,
                username="ivan_<dev>",
                language="ru",
                meme_count=7,
                favorite_count=3,
                last_seen_at=datetime.now(timezone.utc),
                created_at=datetime.now(timezone.utc),
            )
        ]
        with patch(
            "memegen.handlers.admin.list_recent_users",
            new=AsyncMock(return_value=recent),
        ):
            await on_admin_dashboard(cb, AdminCallback(action=AdminAction.USERS), session)

        users_text = cb.message.edit_text.call_args.args[0]
        assert "@ivan_&lt;dev&gt;" in users_text
        assert "lang: <b>ru</b>" in users_text
        assert "memes: <b>7</b> (⭐ 3)" in users_text

        await on_admin_dashboard(cb, AdminCallback(action=AdminAction.ERRORS), session)
        err_text = cb.message.edit_text.call_args.args[0]
        assert "Slow FFmpeg &lt;warn&gt;" in err_text
        assert "Sample error" in err_text
        assert "Bot polled cleanly" not in err_text
    finally:
        logging.getLogger().removeHandler(handler)
        clear_log_buffer()


async def test_admin_logs_command_and_file_export(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_log_buffer()
    handler = install_log_buffer()
    logger = logging.getLogger("memegen.test_logs")
    logger.setLevel(logging.INFO)
    logger.info("Startup complete")
    logger.error("Boom")

    try:
        assert get_log_summary().error_count == 1
        assert len(get_recent_logs(limit=10, min_level=logging.ERROR)) == 1

        monkeypatch.setattr("memegen.handlers.admin.settings.admin_telegram_ids", "100")

        msg = MagicMock()
        msg.from_user = SimpleNamespace(id=100)
        msg.text = "/logs error"
        msg.answer = AsyncMock()
        msg.answer_document = AsyncMock()

        await cmd_logs(msg)
        msg.answer.assert_awaited_once()
        assert "Boom" in msg.answer.call_args.args[0]
        assert "Startup complete" not in msg.answer.call_args.args[0]

        msg.text = "/logs file"
        await cmd_logs(msg)
        msg.answer_document.assert_awaited_once()
        doc = msg.answer_document.call_args.kwargs["document"]
        assert doc.filename == "memegen_logs.txt"
        assert b"Startup complete" in doc.data
        assert b"Boom" in doc.data
    finally:
        logging.getLogger().removeHandler(handler)
        clear_log_buffer()
