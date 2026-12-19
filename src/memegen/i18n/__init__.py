"""Key-based JSON internationalization (i18n) with English fallback."""

from memegen.i18n.languages import (
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
    LanguageOption,
    get_language_option,
    is_supported_language,
    normalize_language,
)
from memegen.i18n.translator import LOCALES_DIR, load_translations, t

__all__ = [
    "DEFAULT_LANGUAGE",
    "LOCALES_DIR",
    "LanguageOption",
    "SUPPORTED_LANGUAGES",
    "get_language_option",
    "is_supported_language",
    "load_translations",
    "normalize_language",
    "t",
]
