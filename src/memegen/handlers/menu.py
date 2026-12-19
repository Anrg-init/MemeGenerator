from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import CallbackQuery

from memegen.handlers.start import send_tutorial
from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.keyboards import (
    MainMenuAction,
    MainMenuCallback,
    template_type_keyboard,
)
from memegen.states import EditorStates

router = Router(name="menu")

_MEDIA_PROMPTS: dict[MainMenuAction, tuple[State, str]] = {
    MainMenuAction.IMAGE: (
        EditorStates.waiting_image,
        "menu.prompt.image",
    ),
    MainMenuAction.GIF: (
        EditorStates.waiting_gif,
        "menu.prompt.gif",
    ),
    MainMenuAction.STICKER: (
        EditorStates.waiting_sticker,
        "menu.prompt.sticker",
    ),
}


@router.callback_query(MainMenuCallback.filter(F.action == MainMenuAction.TEMPLATE))
async def on_use_template(
    callback: CallbackQuery,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Show the Image vs GIF template category picker."""
    await state.clear()
    await callback.answer()
    if callback.message is not None:
        await callback.message.answer(
            t("templates.pick_type", lang),
            reply_markup=template_type_keyboard(lang=lang),
        )


@router.callback_query(MainMenuCallback.filter(F.action == MainMenuAction.TUTORIAL))
async def on_menu_watch_tutorial(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot | None = None,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send the tutorial video when the 5th Main Menu button is pressed."""
    await state.clear()
    await callback.answer()
    if callback.message is not None:
        await send_tutorial(callback.message, bot, lang)


@router.callback_query(MainMenuCallback.filter())
async def on_select_media_mode(
    callback: CallbackQuery,
    callback_data: MainMenuCallback,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Transition to the selected media input state and prompt the user."""
    target = _MEDIA_PROMPTS.get(callback_data.action)
    if target is None:
        await callback.answer()
        return

    next_state, prompt_key = target
    await state.set_state(next_state)
    await callback.answer()
    if callback.message is not None:
        await callback.message.answer(t(prompt_key, lang))
