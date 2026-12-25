from __future__ import annotations

import json
import string
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from memegen.handlers.languages import (
    cmd_languages,
    on_language_cancel,
    on_language_selected,
)
from memegen.i18n import (
    DEFAULT_LANGUAGE,
    LOCALES_DIR,
    SUPPORTED_LANGUAGES,
    load_translations,
    normalize_language,
    t,
)
from memegen.keyboards import LanguageCallback, language_keyboard
from memegen.middlewares.i18n import I18nMiddleware
from memegen.services.lang_cache import clear_language_cache


def _placeholders(template: str) -> set[str]:
    formatter = string.Formatter()
    return {
        field_name
        for _, field_name, _, _ in formatter.parse(template)
        if field_name is not None
    }


def _make_fsm() -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(),
        key=StorageKey(bot_id=1, chat_id=100, user_id=200),
    )


def test_all_12_locales_exist_with_complete_keys_and_placeholders() -> None:
    assert len(SUPPORTED_LANGUAGES) == 12
    expected_codes = {
        "en",
        "ru",
        "pt-br",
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
    assert {opt.code for opt in SUPPORTED_LANGUAGES} == expected_codes

    catalog = load_translations()
    en_keys = set(catalog[DEFAULT_LANGUAGE].keys())
    assert len(en_keys) > 50

    for opt in SUPPORTED_LANGUAGES:
        locale_path = LOCALES_DIR / f"{opt.code}.json"
        assert locale_path.exists(), f"Missing {locale_path}"
        parsed = json.loads(locale_path.read_text(encoding="utf-8"))
        assert set(parsed.keys()) == en_keys, f"Key mismatch in {opt.code}.json"
        for key, value in parsed.items():
            assert value.strip(), f"Empty translation for {opt.code}.{key}"
            assert _placeholders(value) == _placeholders(
                catalog[DEFAULT_LANGUAGE][key]
            ), f"Placeholder mismatch for {opt.code}.{key}"

        # Enforce Telegram Bot API character limits for localized metadata.
        assert len(parsed["bot.name"]) <= 64, f"bot.name too long in {opt.code}"
        assert len(parsed["bot.short_description"]) <= 120, (
            f"bot.short_description too long in {opt.code}"
        )
        assert len(parsed["bot.description"]) <= 512, (
            f"bot.description too long in {opt.code}"
        )


def test_language_normalization_and_english_fallback() -> None:
    assert normalize_language(None) == "en"
    assert normalize_language("xx-unknown") == "en"
    assert normalize_language("pt_BR") == "pt-br"
    assert normalize_language("pt") == "pt-br"
    assert normalize_language("ru-RU") == "ru"

    # Unknown language falls back to English
    assert t("menu.btn.image", "xx") == "🖼 Image meme"
    # Missing key returns key safely
    assert t("nonexistent.key", "ru") == "nonexistent.key"


def test_language_keyboard_flags_and_omitted_flags_for_ca_gl() -> None:
    kb = language_keyboard(current_lang="ru", source="menu", show_cancel=True)
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert "✓ 🇷🇺 Русский" in labels
    assert "🇺🇸 English" in labels
    assert "Català" in labels
    assert "Galego" in labels
    assert "Отмена" in labels  # Russian cancel label


async def test_cmd_languages_and_selection_flow() -> None:
    clear_language_cache()
    msg = MagicMock()
    msg.answer = AsyncMock()
    state = _make_fsm()

    await cmd_languages(msg, state, lang="en")
    msg.answer.assert_awaited_once()
    assert msg.answer.call_args.args[0] == "Choose your language:"

    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=555, username="ivan", first_name="Ivan")
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_text = AsyncMock()
    bot = MagicMock()
    bot.me = AsyncMock(return_value=SimpleNamespace(username="MemeGenerateBot"))
    bot.set_my_commands = AsyncMock()
    session = AsyncMock()

    with patch(
        "memegen.handlers.languages.set_user_language",
        new_callable=AsyncMock,
    ) as mock_set_lang:
        await on_language_selected(
            callback=cb,
            callback_data=LanguageCallback(code="ru", source="start"),
            bot=bot,
            session=session,
            state=state,
        )

    mock_set_lang.assert_awaited_once_with(
        session=session,
        telegram_id=555,
        language="ru",
        username="ivan",
    )
    bot.set_my_commands.assert_awaited_once()
    cb.message.edit_text.assert_awaited_once()
    text = cb.message.edit_text.call_args.args[0]
    assert "Привет, Ivan! Добро пожаловать в MemeGenerate 👋" in text
    assert "@MemeGenerateBot" in text
    menu_kb = cb.message.edit_text.call_args.kwargs["reply_markup"]
    menu_labels = [b.text for row in menu_kb.inline_keyboard for b in row]
    assert menu_labels == [
        "🖼 Мем-картинка",
        "🎞 GIF-мем",
        "😀 Стикер-мем",
        "📚 Шаблоны",
        "🎬 Смотреть обучение",
    ]


def test_start_welcome_renders_across_all_12_languages() -> None:
    for opt in SUPPORTED_LANGUAGES:
        rendered = t(
            "start.welcome",
            opt.code,
            name="Anrg",
            bot_ref="@MemeGenerateBot",
        )
        assert "Anrg" in rendered
        assert "MemeGenerate" in rendered
        assert "@MemeGenerateBot" in rendered
        assert "👋" in rendered


async def test_on_language_cancel() -> None:
    cb = MagicMock()
    cb.answer = AsyncMock()
    cb.message = MagicMock()
    cb.message.edit_text = AsyncMock()
    state = _make_fsm()

    await on_language_cancel(cb, state, lang="es")
    cb.message.edit_text.assert_awaited_once_with("Selección de idioma cancelada.")


async def test_i18n_middleware_injects_and_caches_language() -> None:
    clear_language_cache()
    middleware = I18nMiddleware()
    captured: list[str] = []

    async def handler(_event, data):
        captured.append(data["lang"])
        return "ok"

    session = MagicMock(spec=[])  # Not AsyncSession -> falls back safely to 'en'
    await middleware(handler, MagicMock(), {"event_from_user": SimpleNamespace(id=1)})
    assert captured == ["en"]

    from sqlalchemy.ext.asyncio import AsyncSession

    async_session = AsyncMock(spec=AsyncSession)
    with patch(
        "memegen.middlewares.i18n.get_user_language",
        new=AsyncMock(return_value="de"),
    ) as mock_get:
        await middleware(
            handler,
            MagicMock(),
            {"event_from_user": SimpleNamespace(id=42), "session": async_session},
        )
        # Second call hits cache, does not query DB again
        await middleware(
            handler,
            MagicMock(),
            {"event_from_user": SimpleNamespace(id=42), "session": async_session},
        )

    mock_get.assert_awaited_once_with(async_session, 42)
    assert captured == ["en", "de", "de"]
