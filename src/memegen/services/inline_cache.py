from __future__ import annotations

import time
from collections import OrderedDict

INLINE_CACHE_TTL_SECONDS = 30.0
MAX_INLINE_CACHE_USERS = 500

FavoriteRow = tuple[int, str, str]

# Bounded LRU+TTL cache of page-0 favorites keyed by telegram_id so repeated
# inline queries / typing bursts skip database round-trips entirely.
_FAVORITES_CACHE: OrderedDict[int, tuple[float, list[FavoriteRow], bool]] = OrderedDict()


def invalidate_inline_cache(telegram_id: int) -> None:
    """Drop cached inline favorites for telegram_id after a favorite toggle."""
    _FAVORITES_CACHE.pop(telegram_id, None)


def clear_inline_cache() -> None:
    """Clear the entire inline favorites cache."""
    _FAVORITES_CACHE.clear()


def get_cached_favorites(telegram_id: int) -> tuple[list[FavoriteRow], bool] | None:
    """Return cached page-0 favorites if present and unexpired, else None."""
    entry = _FAVORITES_CACHE.get(telegram_id)
    if entry is None:
        return None
    expires_at, rows, has_more = entry
    if time.monotonic() >= expires_at:
        _FAVORITES_CACHE.pop(telegram_id, None)
        return None
    _FAVORITES_CACHE.move_to_end(telegram_id)
    return rows, has_more


def set_cached_favorites(
    telegram_id: int,
    rows: list[FavoriteRow],
    has_more: bool,
) -> None:
    """Store page-0 favorites in the bounded LRU+TTL cache."""
    _FAVORITES_CACHE[telegram_id] = (
        time.monotonic() + INLINE_CACHE_TTL_SECONDS,
        rows,
        has_more,
    )
    _FAVORITES_CACHE.move_to_end(telegram_id)
    while len(_FAVORITES_CACHE) > MAX_INLINE_CACHE_USERS:
        _FAVORITES_CACHE.popitem(last=False)
