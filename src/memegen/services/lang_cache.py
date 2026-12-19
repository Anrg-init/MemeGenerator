from __future__ import annotations

import time
from collections import OrderedDict

_LANG_TTL_SECONDS = 600.0
_LANG_MAX_ENTRIES = 5_000

_lang_cache: OrderedDict[int, tuple[float, str]] = OrderedDict()


def get_cached_language(telegram_id: int) -> str | None:
    """Return cached language code if fresh, or None on miss/expiry."""
    entry = _lang_cache.get(telegram_id)
    if entry is None:
        return None
    expires_at, code = entry
    if expires_at < time.monotonic():
        _lang_cache.pop(telegram_id, None)
        return None
    _lang_cache.move_to_end(telegram_id)
    return code


def set_cached_language(telegram_id: int, code: str) -> None:
    """Cache a user's normalized language code."""
    _lang_cache[telegram_id] = (time.monotonic() + _LANG_TTL_SECONDS, code)
    _lang_cache.move_to_end(telegram_id)
    while len(_lang_cache) > _LANG_MAX_ENTRIES:
        _lang_cache.popitem(last=False)


def invalidate_language_cache(telegram_id: int) -> None:
    """Evict a user's cached language."""
    _lang_cache.pop(telegram_id, None)


def clear_language_cache() -> None:
    """Clear the language cache (used in tests)."""
    _lang_cache.clear()
