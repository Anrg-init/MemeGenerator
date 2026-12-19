from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from memegen.handlers.menu import (
    on_menu_watch_tutorial,
    on_select_media_mode,
    on_use_template,
)
from memegen.keyboards import MainMenuAction, MainMenuCallback
from memegen.states import EditorStates


@pytest.mark.parametrize(
    ("action", "expected_state", "expected_snippet"),
    [
        (MainMenuAction.IMAGE, EditorStates.waiting_image, "image"),
        (MainMenuAction.GIF, EditorStates.waiting_gif, "GIF"),
        (MainMenuAction.STICKER, EditorStates.waiting_sticker, "sticker, photo, or GIF"),
    ],
)
async def test_select_media_mode_sets_state_and_prompts(
    action: MainMenuAction,
    expected_state,
    expected_snippet: str,
) -> None:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer = AsyncMock()
    state = AsyncMock()

    await on_select_media_mode(
        callback=callback,
        callback_data=MainMenuCallback(action=action),
        state=state,
    )

    state.set_state.assert_awaited_once_with(expected_state)
    callback.answer.assert_awaited_once()
    callback.message.answer.assert_awaited_once()
    assert expected_snippet in callback.message.answer.call_args.args[0]


async def test_use_template_clears_state_and_replies() -> None:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer = AsyncMock()
    state = AsyncMock()

    await on_use_template(callback=callback, state=state)

    state.clear.assert_awaited_once()
    callback.answer.assert_awaited_once()
    callback.message.answer.assert_awaited_once()
    assert "template type" in callback.message.answer.call_args.args[0].lower()
    assert callback.message.answer.call_args.kwargs["reply_markup"] is not None


async def test_menu_watch_tutorial_sends_video() -> None:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message = MagicMock()
    callback.message.answer_video = AsyncMock()
    state = AsyncMock()

    with patch("memegen.handlers.start.settings") as mock_settings:
        mock_settings.tutorial_video_file_id = "BAAC_MENU_TUTORIAL"
        await on_menu_watch_tutorial(callback=callback, state=state, bot=None, lang="en")

    state.clear.assert_awaited_once()
    callback.answer.assert_awaited_once()
    callback.message.answer_video.assert_awaited_once()
    assert callback.message.answer_video.call_args.kwargs["video"] == "BAAC_MENU_TUTORIAL"
