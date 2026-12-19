from __future__ import annotations

from dataclasses import dataclass

DEFAULT_LANGUAGE = "en"


@dataclass(frozen=True, slots=True)
class LanguageOption:
    """Metadata for a supported bot UI language."""

    code: str
    label: str
    telegram_code: str


# Ordered for the 2-column inline language picker.
# Catalan (ca) and Galician (gl) omit flags per user preference.
SUPPORTED_LANGUAGES: tuple[LanguageOption, ...] = (
    LanguageOption(code="en", label="🇺🇸 English", telegram_code="en"),
    LanguageOption(code="ru", label="🇷🇺 Русский", telegram_code="ru"),
    LanguageOption(code="pt-br", label="🇧🇷 Português BR", telegram_code="pt"),
    LanguageOption(code="he", label="🇮🇱 עברית", telegram_code="he"),
    LanguageOption(code="it", label="🇮🇹 Italiano", telegram_code="it"),
    LanguageOption(code="es", label="🇪🇸 Español", telegram_code="es"),
    LanguageOption(code="ca", label="Català", telegram_code="ca"),
    LanguageOption(code="fa", label="🇮🇷 فارسی", telegram_code="fa"),
    LanguageOption(code="de", label="🇩🇪 Deutsch", telegram_code="de"),
    LanguageOption(code="gl", label="Galego", telegram_code="gl"),
    LanguageOption(code="kk", label="🇰🇿 Қазақ", telegram_code="kk"),
    LanguageOption(code="id", label="🇮🇩 Indonesia", telegram_code="id"),
)

_BY_CODE: dict[str, LanguageOption] = {opt.code: opt for opt in SUPPORTED_LANGUAGES}

_ALIASES: dict[str, str] = {
    "pt": "pt-br",
    "pt_br": "pt-br",
    "pt-br": "pt-br",
    "iw": "he",
    "in": "id",
    "kz": "kk",
}


def is_supported_language(code: str | None) -> bool:
    """Return True if `code` matches a supported language (or known alias)."""
    if not code:
        return False
    cleaned = code.strip().lower().replace("_", "-")
    return cleaned in _BY_CODE or cleaned in _ALIASES


def normalize_language(code: str | None) -> str:
    """Normalize a language code to a supported locale, falling back to English."""
    if not code:
        return DEFAULT_LANGUAGE
    cleaned = code.strip().lower().replace("_", "-")
    if cleaned in _BY_CODE:
        return cleaned
    if cleaned in _ALIASES:
        return _ALIASES[cleaned]
    base = cleaned.split("-", 1)[0]
    if base in _BY_CODE:
        return base
    if base in _ALIASES:
        return _ALIASES[base]
    return DEFAULT_LANGUAGE


def get_language_option(code: str | None) -> LanguageOption:
    """Return LanguageOption for `code`, falling back to English."""
    return _BY_CODE[normalize_language(code)]
