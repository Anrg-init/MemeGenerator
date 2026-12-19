from __future__ import annotations

from unittest.mock import patch

import pytest

from memegen.services.inline_cache import (
    MAX_INLINE_CACHE_USERS,
    clear_inline_cache,
    get_cached_favorites,
    invalidate_inline_cache,
    set_cached_favorites,
)


@pytest.fixture(autouse=True)
def _reset_cache():
    clear_inline_cache()
    yield
    clear_inline_cache()


def test_inline_cache_hit_invalidation_and_ttl_expiry() -> None:
    with patch("memegen.services.inline_cache.time.monotonic", return_value=100.0):
        set_cached_favorites(10, [(1, "image", "f1")], False)
        assert get_cached_favorites(10) == ([(1, "image", "f1")], False)

    # Expired after TTL (30s)
    with patch("memegen.services.inline_cache.time.monotonic", return_value=135.0):
        assert get_cached_favorites(10) is None

    with patch("memegen.services.inline_cache.time.monotonic", return_value=200.0):
        set_cached_favorites(10, [(2, "gif", "f2")], True)
        invalidate_inline_cache(10)
        assert get_cached_favorites(10) is None


def test_inline_cache_evicts_oldest_when_full() -> None:
    with patch("memegen.services.inline_cache.time.monotonic", return_value=100.0):
        for tg_id in range(MAX_INLINE_CACHE_USERS + 5):
            set_cached_favorites(tg_id, [(tg_id, "image", f"f{tg_id}")], False)

        assert get_cached_favorites(0) is None
        assert get_cached_favorites(MAX_INLINE_CACHE_USERS + 4) is not None
