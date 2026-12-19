from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.types import MenuButtonCommands

from memegen.bot import BOT_COMMANDS, configure_bot_ui, create_dispatcher
from memegen.handlers.start import (
    cmd_start,
    cmd_tutorial,
    on_start_create_meme,
    on_start_watch_tutorial,
)
from memegen.keyboards import (
    LanguageCallback,
    MainMenuAction,
    MainMenuCallback,
    StartMenuAction,
    StartMenuCallback,
)
from memegen.middlewares import DbSessionMiddleware, I18nMiddleware


async def test_cmd_start_first_time_asks_language_first() -> None:
    message = MagicMock()
    message.from_user = SimpleNamespace(
        id=123456789,
        username="new_user",
        first_name="Ivan",
    )
    message.answer = AsyncMock()
    session = AsyncMock()
    state = AsyncMock()

    with patch(
        "memegen.handlers.start.upsert_user",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=1, language=None),
    ):
        await cmd_start(message, session, state)

    state.clear.assert_awaited_once()
    message.answer.assert_awaited_once()
    assert message.answer.call_args.args[0] == "Choose your language:"
    markup = message.answer.call_args.kwargs["reply_markup"]
    buttons = [btn for row in markup.inline_keyboard for btn in row]
    assert len(buttons) == 12
    assert LanguageCallback.unpack(buttons[0].callback_data).source == "start"


async def test_cmd_start_registers_user_and_replies_with_4_buttons() -> None:
    message = MagicMock()
    message.from_user = SimpleNamespace(
        id=123456789,
        username="meme_user",
        first_name="Alex <script>",
    )
    message.answer = AsyncMock()
    session = AsyncMock()
    state = AsyncMock()

    with patch(
        "memegen.handlers.start.upsert_user",
        new_callable=AsyncMock,
        return_value=SimpleNamespace(id=1, language="en"),
    ) as mock_upsert:
        await cmd_start(message, session, state)

    state.clear.assert_awaited_once()
    mock_upsert.assert_awaited_once_with(
        session=session,
        telegram_id=123456789,
        username="meme_user",
    )
    message.answer.assert_awaited_once()
    reply_text = message.answer.call_args.args[0]
    assert "Hi Alex &lt;script&gt;! Welcome to MemeGenerate 👋" in reply_text
    assert "Choose how you'd like to create a meme." in reply_text
    assert "@MemeGenerateBot" in reply_text

    markup = message.answer.call_args.kwargs["reply_markup"]
    buttons = [btn for row in markup.inline_keyboard for btn in row]
    assert [btn.text for btn in buttons] == [
        "🖼 Image meme",
        "🎞 GIF meme",
        "😀 Sticker meme",
        "📚 Use template",
        "🎬 Watch Tutorial",
    ]
    assert [btn.callback_data for btn in buttons] == [
        MainMenuCallback(action=MainMenuAction.IMAGE).pack(),
        MainMenuCallback(action=MainMenuAction.GIF).pack(),
        MainMenuCallback(action=MainMenuAction.STICKER).pack(),
        MainMenuCallback(action=MainMenuAction.TEMPLATE).pack(),
        MainMenuCallback(action=MainMenuAction.TUTORIAL).pack(),
    ]


async def test_cmd_start_ignores_missing_from_user() -> None:
    message = MagicMock()
    message.from_user = None
    message.answer = AsyncMock()
    session = AsyncMock()
    state = AsyncMock()

    with patch("memegen.handlers.start.upsert_user", new_callable=AsyncMock) as mock_upsert:
        await cmd_start(message, session, state)

    state.clear.assert_not_awaited()
    mock_upsert.assert_not_awaited()
    message.answer.assert_not_awaited()


def test_create_dispatcher_wires_router_and_middleware() -> None:
    dp = create_dispatcher()
    assert len(dp.sub_routers) == 1
    assert dp.sub_routers[0].name == "root"
    assert [r.name for r in dp.sub_routers[0].sub_routers] == [
        "admin",
        "start",
        "languages",
        "menu",
        "templates",
        "meme_actions",
        "collections",
        "inline",
        "editor",
    ]
    editor_router = dp.sub_routers[0].sub_routers[-1]
    assert [r.name for r in editor_router.sub_routers] == [
        "editor_common",
        "editor_image",
        "editor_gif",
        "editor_sticker",
    ]
    assert any(isinstance(m, DbSessionMiddleware) for m in dp.update.outer_middleware)
    assert any(isinstance(m, I18nMiddleware) for m in dp.update.outer_middleware)


async def test_configure_bot_ui_registers_commands_and_menu_button() -> None:
    bot = MagicMock()
    bot.set_my_commands = AsyncMock()
    bot.set_chat_menu_button = AsyncMock()
    bot.get_my_name = AsyncMock(return_value=SimpleNamespace(name=""))
    bot.set_my_name = AsyncMock()
    bot.get_my_short_description = AsyncMock(
        return_value=SimpleNamespace(short_description="")
    )
    bot.set_my_short_description = AsyncMock()
    bot.get_my_description = AsyncMock(return_value=SimpleNamespace(description=""))
    bot.set_my_description = AsyncMock()

    await configure_bot_ui(bot)

    assert bot.set_my_commands.await_count >= 1
    commands = bot.set_my_commands.call_args_list[0].args[0]
    assert [c.command for c in commands] == [
        "start",
        "templates",
        "collections",
        "languages",
        "help",
        "cancel",
    ]
    assert len(commands) == len(BOT_COMMANDS)

    bot.set_chat_menu_button.assert_awaited_once()
    menu_btn = bot.set_chat_menu_button.call_args.kwargs["menu_button"]
    assert isinstance(menu_btn, MenuButtonCommands)

    assert bot.set_my_name.await_count == 12
    assert bot.set_my_short_description.await_count == 12
    assert bot.set_my_description.await_count == 12
    assert bot.set_my_name.call_args_list[0].kwargs["language_code"] is None
    localized_codes = {
        call.kwargs["language_code"] for call in bot.set_my_description.call_args_list[1:]
    }
    assert localized_codes == {
        "ru",
        "pt",
        "es",
        "id",
        "it",
        "de",
        "kk",
        "ca",
        "gl",
        "he",
        "fa",
    }


async def test_configure_bot_ui_skips_unchanged_metadata() -> None:
    from memegen.i18n import t

    bot = MagicMock()
    bot.set_my_commands = AsyncMock()
    bot.set_chat_menu_button = AsyncMock()
    bot.get_my_name = AsyncMock(
        side_effect=lambda language_code=None: SimpleNamespace(
            name=t("bot.name", language_code or "en")
        )
    )
    bot.set_my_name = AsyncMock()
    bot.get_my_short_description = AsyncMock(
        side_effect=lambda language_code=None: SimpleNamespace(
            short_description=t("bot.short_description", language_code or "en")
        )
    )
    bot.set_my_short_description = AsyncMock()
    bot.get_my_description = AsyncMock(
        side_effect=lambda language_code=None: SimpleNamespace(
            description=t("bot.description", language_code or "en")
        )
    )
    bot.set_my_description = AsyncMock()

    await configure_bot_ui(bot)

    bot.set_my_name.assert_not_awaited()
    bot.set_my_short_description.assert_not_awaited()
    bot.set_my_description.assert_not_awaited()


async def test_onboarding_create_meme_opens_main_menu() -> None:
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=1, first_name="Anrg")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.video = None
    cb.message.edit_text = AsyncMock()
    cb.message.answer = AsyncMock()
    state = AsyncMock()

    await on_start_create_meme(cb, state, bot=None, lang="en")
    state.clear.assert_awaited_once()
    cb.answer.assert_awaited_once()
    cb.message.edit_text.assert_awaited_once()
    markup = cb.message.edit_text.call_args.kwargs["reply_markup"]
    buttons = [btn for row in markup.inline_keyboard for btn in row]
    assert [btn.callback_data for btn in buttons] == [
        MainMenuCallback(action=MainMenuAction.IMAGE).pack(),
        MainMenuCallback(action=MainMenuAction.GIF).pack(),
        MainMenuCallback(action=MainMenuAction.STICKER).pack(),
        MainMenuCallback(action=MainMenuAction.TEMPLATE).pack(),
        MainMenuCallback(action=MainMenuAction.TUTORIAL).pack(),
    ]

    # When clicked from beneath a tutorial video, sends a fresh main menu message.
    cb2 = MagicMock()
    cb2.from_user = SimpleNamespace(id=1, first_name="Anrg")
    cb2.answer = AsyncMock()
    cb2.message = MagicMock()
    cb2.message.video = SimpleNamespace(file_id="vid_1")
    cb2.message.answer = AsyncMock()
    await on_start_create_meme(cb2, state, bot=None, lang="en")
    cb2.message.answer.assert_awaited_once()


async def test_watch_tutorial_sends_video_and_fallback() -> None:
    cb = MagicMock()
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.answer_video = AsyncMock()
    cb.message.answer = AsyncMock()
    state = AsyncMock()

    with patch("memegen.handlers.start.settings") as mock_settings:
        mock_settings.tutorial_video_file_id = "BAACAgIAAxkBAAI_tutorial"
        await on_start_watch_tutorial(cb, state, bot=None, lang="en")

    cb.message.answer_video.assert_awaited_once()
    kwargs = cb.message.answer_video.call_args.kwargs
    assert kwargs["video"] == "BAACAgIAAxkBAAI_tutorial"
    assert kwargs["supports_streaming"] is True
    assert "@MemeGenerateBot" in kwargs["caption"]
    btn = kwargs["reply_markup"].inline_keyboard[0][0]
    assert StartMenuCallback.unpack(btn.callback_data).action == StartMenuAction.CREATE

    # Fallback when file_id is missing
    msg = MagicMock()
    msg.answer_video = AsyncMock()
    msg.answer = AsyncMock()
    with patch("memegen.handlers.start.settings") as mock_settings:
        mock_settings.tutorial_video_file_id = ""
        await cmd_tutorial(msg, state, bot=None, lang="en")

    msg.answer_video.assert_not_awaited()
    msg.answer.assert_awaited_once()
    assert "temporarily unavailable" in msg.answer.call_args.args[0]
