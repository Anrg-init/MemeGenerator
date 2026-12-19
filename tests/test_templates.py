from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InputMediaAnimation, InputMediaPhoto

from memegen.handlers.editor.common import TEXT_PROMPT_MSG
from memegen.handlers.templates import (
    cmd_templates,
    on_browse_templates,
    on_favorite_template,
    on_swipe_template,
    on_template_back,
    on_use_selected_template,
)
from memegen.keyboards import TemplateAction, TemplateCallback
from memegen.scripts.seed_templates import discover_template_files
from memegen.states import EditorStates


def _make_fsm() -> FSMContext:
    storage = MemoryStorage()
    return FSMContext(
        storage=storage,
        key=StorageKey(bot_id=1, chat_id=100, user_id=200),
    )


def _make_template(tid: int, kind: str, file_id: str) -> SimpleNamespace:
    return SimpleNamespace(id=tid, kind=kind, file_id=file_id, is_active=True)


def _make_callback(*, has_media: bool = False) -> MagicMock:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=200, username="tester")
    cb.answer = AsyncMock()
    msg = MagicMock()
    msg.photo = [MagicMock()] if has_media else None
    msg.animation = None
    msg.video = None
    msg.document = None
    msg.answer = AsyncMock()
    msg.answer_photo = AsyncMock()
    msg.answer_animation = AsyncMock()
    msg.edit_media = AsyncMock()
    msg.edit_text = AsyncMock()
    msg.edit_reply_markup = AsyncMock()
    msg.delete = AsyncMock()
    cb.message = msg
    return cb


async def test_cmd_templates_shows_image_and_gif_picker() -> None:
    msg = MagicMock()
    msg.answer = AsyncMock()
    state = _make_fsm()
    await state.set_state(EditorStates.waiting_image_text)

    await cmd_templates(message=msg, state=state)

    assert await state.get_state() is None
    msg.answer.assert_awaited_once()
    kb = msg.answer.call_args.kwargs["reply_markup"]
    buttons = [btn.text for row in kb.inline_keyboard for btn in row]
    assert "🖼 Image templates" in buttons
    assert "🎞 GIF templates" in buttons


async def test_browse_templates_empty_alerts_user() -> None:
    cb = _make_callback(has_media=False)
    state = _make_fsm()
    session = AsyncMock()

    with patch(
        "memegen.handlers.templates.get_random_active_template",
        new=AsyncMock(return_value=None),
    ):
        await on_browse_templates(
            callback=cb,
            callback_data=TemplateCallback(action=TemplateAction.BROWSE, kind="image"),
            session=session,
            state=state,
        )

    cb.answer.assert_awaited_once_with(
        "No image templates available yet.", show_alert=True
    )
    cb.message.answer_photo.assert_not_awaited()


async def test_browse_templates_from_picker_sends_photo_and_deletes_picker() -> None:
    cb = _make_callback(has_media=False)
    state = _make_fsm()
    session = AsyncMock()
    tpl = _make_template(10, "image", "img_file_10")

    with (
        patch(
            "memegen.handlers.templates.get_random_active_template",
            new=AsyncMock(return_value=tpl),
        ),
        patch(
            "memegen.handlers.templates.is_file_favorited",
            new=AsyncMock(return_value=False),
        ),
    ):
        await on_browse_templates(
            callback=cb,
            callback_data=TemplateCallback(action=TemplateAction.BROWSE, kind="image"),
            session=session,
            state=state,
        )

    cb.message.answer_photo.assert_awaited_once()
    assert cb.message.answer_photo.call_args.kwargs["photo"] == "img_file_10"
    kb = cb.message.answer_photo.call_args.kwargs["reply_markup"]
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert "🎲 1/∞" in labels
    cb.message.delete.assert_awaited_once()
    cb.answer.assert_awaited_once()


async def test_browse_templates_switch_on_media_uses_edit_media() -> None:
    cb = _make_callback(has_media=True)
    state = _make_fsm()
    session = AsyncMock()
    tpl = _make_template(22, "gif", "gif_file_22")

    with (
        patch(
            "memegen.handlers.templates.get_random_active_template",
            new=AsyncMock(return_value=tpl),
        ),
        patch(
            "memegen.handlers.templates.is_file_favorited",
            new=AsyncMock(return_value=True),
        ),
    ):
        await on_browse_templates(
            callback=cb,
            callback_data=TemplateCallback(action=TemplateAction.BROWSE, kind="gif"),
            session=session,
            state=state,
        )

    cb.message.edit_media.assert_awaited_once()
    media = cb.message.edit_media.call_args.kwargs["media"]
    assert isinstance(media, InputMediaAnimation)
    assert media.media == "gif_file_22"
    kb = cb.message.edit_media.call_args.kwargs["reply_markup"]
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert "🎲 1/∞" in labels
    assert "✅ Favorited" in labels


async def test_swipe_shows_random_templates_and_infinity_counter() -> None:
    cb = _make_callback(has_media=True)
    state = _make_fsm()
    await state.update_data(template_kind="image", template_step=1)
    session = AsyncMock()

    tpl_a = _make_template(3, "image", "f3")
    tpl_b = _make_template(1, "image", "f1")

    with (
        patch(
            "memegen.handlers.templates.get_random_active_template",
            new=AsyncMock(side_effect=[tpl_a, tpl_b]),
        ),
        patch(
            "memegen.handlers.templates.is_file_favorited",
            new=AsyncMock(return_value=False),
        ),
    ):
        await on_swipe_template(
            callback=cb,
            callback_data=TemplateCallback(
                action=TemplateAction.PREV, kind="image", template_id=1
            ),
            session=session,
            state=state,
        )

        media = cb.message.edit_media.call_args.kwargs["media"]
        assert isinstance(media, InputMediaPhoto)
        assert media.media == "f3"
        kb1 = cb.message.edit_media.call_args.kwargs["reply_markup"]
        assert [b.text for row in kb1.inline_keyboard for b in row][1] == "🎲 2/∞"

        await on_swipe_template(
            callback=cb,
            callback_data=TemplateCallback(
                action=TemplateAction.NEXT, kind="image", template_id=3
            ),
            session=session,
            state=state,
        )

    media2 = cb.message.edit_media.call_args.kwargs["media"]
    assert media2.media == "f1"
    kb2 = cb.message.edit_media.call_args.kwargs["reply_markup"]
    assert [b.text for row in kb2.inline_keyboard for b in row][1] == "🎲 3/∞"


@pytest.mark.parametrize(
    ("kind", "file_id", "expected_state", "expected_ext"),
    [
        ("image", "tpl_img_99", EditorStates.waiting_image_text, None),
        ("gif", "tpl_gif_77", EditorStates.waiting_gif_text, ".mp4"),
    ],
)
async def test_use_selected_template_redirects_to_existing_editor(
    kind: str,
    file_id: str,
    expected_state,
    expected_ext: str | None,
) -> None:
    cb = _make_callback(has_media=True)
    state = _make_fsm()
    await state.update_data(template_kind=kind, template_step=1)
    session = AsyncMock()
    tpl = _make_template(5, kind, file_id)

    with patch(
        "memegen.handlers.templates.get_active_template",
        new=AsyncMock(return_value=tpl),
    ):
        await on_use_selected_template(
            callback=cb,
            callback_data=TemplateCallback(
                action=TemplateAction.USE, kind=kind, template_id=5
            ),
            session=session,
            state=state,
        )

    assert await state.get_state() == expected_state.state
    data = await state.get_data()
    assert data["source_file_id"] == file_id
    assert data.get("source_ext") == expected_ext
    assert "template_step" not in data

    cb.message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
    cb.message.answer.assert_awaited_once_with(TEXT_PROMPT_MSG)
    cb.answer.assert_awaited_once()


async def test_template_back_to_types_and_menu() -> None:
    cb_media = _make_callback(has_media=True)
    state = _make_fsm()
    await on_template_back(
        callback=cb_media,
        callback_data=TemplateCallback(action=TemplateAction.BACK, kind="types"),
        state=state,
    )
    cb_media.message.answer.assert_awaited_once()
    cb_media.message.delete.assert_awaited_once()

    cb_text = _make_callback(has_media=False)
    await on_template_back(
        callback=cb_text,
        callback_data=TemplateCallback(action=TemplateAction.BACK, kind="menu"),
        state=state,
    )
    cb_text.message.edit_text.assert_awaited_once()


def test_discover_templates_finds_images_and_gifs_and_skips_git_and_oversized(
    tmp_path: Path,
) -> None:
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.jpg").write_bytes(b"img")
    (tmp_path / "images" / "sub").mkdir()
    (tmp_path / "images" / "sub" / "b.png").write_bytes(b"img2")
    (tmp_path / "images" / ".git").mkdir()
    (tmp_path / "images" / ".git" / "ignored.jpg").write_bytes(b"ignored")

    (tmp_path / "gif" / "Cat").mkdir(parents=True)
    (tmp_path / "gif" / "Cat" / "c.gif").write_bytes(b"gif")
    (tmp_path / "gif" / "Cat" / "skip.jpg").write_bytes(b"notgif")

    candidates = discover_template_files(tmp_path)
    images = [c for c in candidates if c.kind == "image"]
    gifs = [c for c in candidates if c.kind == "gif"]
    assert len(images) == 2
    assert len(gifs) == 1


async def test_favorite_template_saves_for_inline_and_toggles() -> None:
    cb = _make_callback(has_media=True)
    state = _make_fsm()
    await state.update_data(template_kind="gif", template_step=2)
    session = AsyncMock()
    tpl = _make_template(8, "gif", "tpl_gif_8")

    with (
        patch(
            "memegen.handlers.templates.get_active_template",
            new=AsyncMock(return_value=tpl),
        ),
        patch(
            "memegen.handlers.templates.upsert_user",
            new=AsyncMock(return_value=SimpleNamespace(id=77)),
        ),
        patch(
            "memegen.handlers.templates.toggle_favorite_by_file_id",
            new=AsyncMock(return_value=True),
        ) as mock_fav,
        patch("memegen.handlers.templates.invalidate_inline_cache") as mock_inv,
    ):
        await on_favorite_template(
            callback=cb,
            callback_data=TemplateCallback(
                action=TemplateAction.FAVORITE, kind="gif", template_id=8
            ),
            session=session,
            state=state,
        )

    mock_fav.assert_awaited_once_with(
        session,
        user_id=77,
        kind="gif",
        file_id="tpl_gif_8",
    )
    mock_inv.assert_called_once_with(200)
    kb = cb.message.edit_reply_markup.call_args.kwargs["reply_markup"]
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert "✅ Favorited" in labels
    assert "Saved to Favorites" in cb.answer.call_args.args[0]


async def test_browse_templates_handles_foreign_bot_file_id_safely() -> None:
    from aiogram.exceptions import TelegramBadRequest

    cb = _make_callback(has_media=False)
    cb.message.answer_photo = AsyncMock(
        side_effect=TelegramBadRequest(
            method=MagicMock(),
            message="Bad Request: wrong file identifier/HTTP URL specified",
        )
    )
    state = _make_fsm()
    session = AsyncMock()
    tpl = _make_template(99, "image", "old_bot_file_id")

    with (
        patch(
            "memegen.handlers.templates.get_random_active_template",
            new=AsyncMock(return_value=tpl),
        ),
        patch(
            "memegen.handlers.templates.is_file_favorited",
            new=AsyncMock(return_value=False),
        ),
    ):
        await on_browse_templates(
            callback=cb,
            callback_data=TemplateCallback(action=TemplateAction.BROWSE, kind="image"),
            session=session,
            state=state,
        )

    cb.answer.assert_awaited_once_with(
        "That template is no longer available.",
        show_alert=True,
    )
