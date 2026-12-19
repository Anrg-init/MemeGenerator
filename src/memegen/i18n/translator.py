from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

from memegen.i18n.languages import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, normalize_language

logger = logging.getLogger(__name__)

LOCALES_DIR = Path(__file__).resolve().parent / "locales"


@lru_cache(maxsize=1)
def load_translations() -> dict[str, dict[str, str]]:
    """Load all locale JSON files from disk once and cache them in memory."""
    catalog: dict[str, dict[str, str]] = {}
    for option in SUPPORTED_LANGUAGES:
        path = LOCALES_DIR / f"{option.code}.json"
        if not path.exists():
            logger.warning("Missing locale file %s; will fall back to English.", path)
            catalog[option.code] = {}
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.exception("Failed to parse locale file %s; falling back to English.", path)
            catalog[option.code] = {}
            continue
        if isinstance(raw, dict):
            catalog[option.code] = {
                str(k): str(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)
            }
        else:
            catalog[option.code] = {}
    return catalog


def t(key: str, lang: str | None = None, **kwargs: object) -> str:
    """Translate `key` for `lang`, always falling back safely to English."""
    catalog = load_translations()
    en_map = catalog.get(DEFAULT_LANGUAGE, {})
    norm_lang = normalize_language(lang)
    lang_map = catalog.get(norm_lang, en_map)

    template = lang_map.get(key) or en_map.get(key)
    if template is None:
        return key

    if not kwargs:
        return template

    try:
        return template.format(**kwargs)
    except Exception:
        en_template = en_map.get(key)
        if en_template is not None:
            try:
                return en_template.format(**kwargs)
            except Exception:
                return en_template
        return template
