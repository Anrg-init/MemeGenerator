from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InputMediaAnimation,
    InputMediaPhoto,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import Template
from memegen.handlers.editor.common import get_text_prompt
from memegen.i18n import DEFAULT_LANGUAGE, t
from memegen.keyboards import (
    TemplateAction,
    TemplateCallback,
    main_menu_keyboard,
    template_browser_keyboard,
    template_type_keyboard,
)
from memegen.repositories.memes import (
    is_file_favorited,
    toggle_favorite_by_file_id,
)
from memegen.repositories.templates import (
    TEMPLATE_KINDS,
    get_active_template,
    get_random_active_template,
)
from memegen.repositories.users import upsert_user
from memegen.services.inline_cache import invalidate_inline_cache
from memegen.states import EditorStates

logger = logging.getLogger(__name__)

router = Router(name="templates")

_CAPTION_KEYS: dict[str, str] = {
    "image": "templates.caption.image",
    "gif": "templates.caption.gif",
}


def _template_caption(kind: str, lang: str) -> str:
    key = _CAPTION_KEYS.get(kind, "templates.caption.default")
    return t(key, lang)


def _build_template_media(
    template: Template,
    lang: str,
) -> InputMediaPhoto | InputMediaAnimation:
    caption = _template_caption(template.kind, lang)
    if template.kind == "gif":
        return InputMediaAnimation(media=template.file_id, caption=caption)
    return InputMediaPhoto(media=template.file_id, caption=caption)


def _message_has_media(message: Message) -> bool:
    return bool(
        message.photo or message.animation or message.video or message.document
    )


async def _send_template_preview(
    message: Message,
    template: Template,
    reply_markup: InlineKeyboardMarkup,
    lang: str,
) -> None:
    caption = _template_caption(template.kind, lang)
    if template.kind == "gif":
        await message.answer_animation(
            animation=template.file_id,
            caption=caption,
            reply_markup=reply_markup,
        )
    else:
        await message.answer_photo(
            photo=template.file_id,
            caption=caption,
            reply_markup=reply_markup,
        )


_MAX_TEMPLATE_ATTEMPTS = 3


async def _show_random_template(
    callback: CallbackQuery,
    session: AsyncSession,
    state: FSMContext,
    *,
    kind: str,
    step: int,
    lang: str,
) -> None:
    """Pick a random active template of `kind` and render/update the single screen."""
    msg = callback.message
    exclude_id: int | None = None
    last_error: TelegramBadRequest | None = None

    for _ in range(_MAX_TEMPLATE_ATTEMPTS):
        template = await get_random_active_template(
            session,
            kind=kind,
            exclude_id=exclude_id,
        )
        if template is None:
            await callback.answer(
                t("templates.none_available", lang, kind=kind),
                show_alert=True,
            )
            return

        is_fav = False
        if callback.from_user is not None:
            is_fav = await is_file_favorited(
                session,
                telegram_id=callback.from_user.id,
                file_id=template.file_id,
            )

        kb = template_browser_keyboard(
            kind=kind,
            template_id=template.id,
            step=step,
            is_favorite=is_fav,
            lang=lang,
        )

        if msg is None:
            await state.update_data(template_kind=kind, template_step=step)
            await callback.answer()
            return

        try:
            if _message_has_media(msg):
                try:
                    await msg.edit_media(
                        media=_build_template_media(template, lang),
                        reply_markup=kb,
                    )
                except TelegramBadRequest as exc:
                    if "message is not modified" not in str(exc).lower():
                        raise
            else:
                await _send_template_preview(msg, template, kb, lang)
                try:
                    await msg.delete()
                except TelegramBadRequest:
                    pass

            await state.update_data(template_kind=kind, template_step=step)
            await callback.answer()
            return
        except TelegramBadRequest as exc:
            last_error = exc
            logger.warning(
                "Failed to display template id=%s kind=%s: %s",
                template.id,
                kind,
                exc,
            )
            exclude_id = template.id

    logger.error(
        "Unable to display any %s template after %d attempt(s): %s",
        kind,
        _MAX_TEMPLATE_ATTEMPTS,
        last_error,
    )
    await callback.answer(t("templates.not_available", lang), show_alert=True)


@router.message(Command("templates"))
async def cmd_templates(
    message: Message,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Show the template type picker (Images or GIFs)."""
    await state.clear()
    await message.answer(
        t("templates.pick_type", lang),
        reply_markup=template_type_keyboard(lang=lang),
    )


@router.callback_query(TemplateCallback.filter(F.action == TemplateAction.BROWSE))
async def on_browse_templates(
    callback: CallbackQuery,
    callback_data: TemplateCallback,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Open or switch to Image or GIF templates and show a random template."""
    kind = callback_data.kind
    if kind not in TEMPLATE_KINDS:
        await callback.answer(t("templates.unsupported_type", lang), show_alert=True)
        return

    await _show_random_template(
        callback,
        session,
        state,
        kind=kind,
        step=1,
        lang=lang,
    )


@router.callback_query(
    TemplateCallback.filter(
        F.action.in_({TemplateAction.PREV, TemplateAction.NEXT, TemplateAction.RANDOM})
    )
)
async def on_swipe_template(
    callback: CallbackQuery,
    callback_data: TemplateCallback,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Show another random template in-place."""
    kind = callback_data.kind
    if kind not in TEMPLATE_KINDS:
        await callback.answer(t("templates.unsupported_type", lang), show_alert=True)
        return

    data = await state.get_data()
    stored_kind = data.get("template_kind")
    stored_step = data.get("template_step")
    if stored_kind == kind and isinstance(stored_step, int) and stored_step >= 1:
        next_step = stored_step + 1
    else:
        next_step = 2

    await _show_random_template(
        callback,
        session,
        state,
        kind=kind,
        step=next_step,
        lang=lang,
    )


@router.callback_query(TemplateCallback.filter(F.action == TemplateAction.USE))
async def on_use_selected_template(
    callback: CallbackQuery,
    callback_data: TemplateCallback,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Send the selected image or GIF template straight into the existing editor flow."""
    template = await get_active_template(session, callback_data.template_id)
    if template is None:
        await callback.answer(t("templates.not_available", lang), show_alert=True)
        return

    await state.clear()
    if template.kind == "image":
        await state.update_data(source_file_id=template.file_id)
        await state.set_state(EditorStates.waiting_image_text)
    elif template.kind == "gif":
        await state.update_data(source_file_id=template.file_id, source_ext=".mp4")
        await state.set_state(EditorStates.waiting_gif_text)
    else:
        await callback.answer(t("templates.unsupported_type", lang), show_alert=True)
        return

    await callback.answer()
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass
        await callback.message.answer(get_text_prompt(lang))


@router.callback_query(TemplateCallback.filter(F.action == TemplateAction.FAVORITE))
async def on_favorite_template(
    callback: CallbackQuery,
    callback_data: TemplateCallback,
    session: AsyncSession,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Save or unsave a template directly to the user's Favorites for inline mode."""
    if callback.from_user is None:
        await callback.answer()
        return

    template = await get_active_template(session, callback_data.template_id)
    if template is None:
        await callback.answer(t("templates.not_available", lang), show_alert=True)
        return

    user = await upsert_user(
        session=session,
        telegram_id=callback.from_user.id,
        username=callback.from_user.username,
    )
    new_fav = await toggle_favorite_by_file_id(
        session,
        user_id=user.id,
        kind=template.kind,
        file_id=template.file_id,
    )
    invalidate_inline_cache(callback.from_user.id)

    data = await state.get_data()
    stored_step = data.get("template_step")
    step = stored_step if isinstance(stored_step, int) and stored_step >= 1 else 1
    if callback.message is not None:
        try:
            await callback.message.edit_reply_markup(
                reply_markup=template_browser_keyboard(
                    kind=template.kind,
                    template_id=template.id,
                    step=step,
                    is_favorite=new_fav,
                    lang=lang,
                )
            )
        except TelegramBadRequest:
            pass

    await callback.answer(
        t("templates.favorite_saved", lang)
        if new_fav
        else t("templates.favorite_removed", lang)
    )


@router.callback_query(TemplateCallback.filter(F.action == TemplateAction.BACK))
async def on_template_back(
    callback: CallbackQuery,
    callback_data: TemplateCallback,
    state: FSMContext,
    lang: str = DEFAULT_LANGUAGE,
) -> None:
    """Navigate back to template type picker or main menu."""
    await state.clear()
    await callback.answer()
    msg = callback.message
    if msg is None:
        return

    if callback_data.kind == "menu":
        text = t("menu.choose", lang)
        kb = main_menu_keyboard(lang=lang)
    else:
        text = t("templates.pick_type", lang)
        kb = template_type_keyboard(lang=lang)

    if _message_has_media(msg):
        await msg.answer(text, reply_markup=kb)
        try:
            await msg.delete()
        except TelegramBadRequest:
            pass
    else:
        try:
            await msg.edit_text(text, reply_markup=kb)
        except TelegramBadRequest:
            await msg.answer(text, reply_markup=kb)
