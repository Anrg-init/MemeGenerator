from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.session import dispose_engine, get_engine
from memegen.repositories.collections import add_meme_to_collection, create_collection
from memegen.repositories.memes import create_meme
from memegen.repositories.stats import get_bot_stats, list_recent_users
from memegen.repositories.templates import bulk_insert_templates
from memegen.repositories.users import set_user_language, upsert_user

pytestmark = pytest.mark.skipif(
    not settings.database_url,
    reason="DATABASE_URL is not configured",
)


@pytest.fixture
async def db_session():
    """Provide an isolated AsyncSession wrapped in a rolled-back transaction."""
    engine = get_engine()
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            session = AsyncSession(bind=conn, expire_on_commit=False)
            try:
                yield session
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await dispose_engine()


async def test_stats_repository_queries(db_session: AsyncSession) -> None:
    u1 = await set_user_language(
        db_session,
        telegram_id=-9000000401,
        language="ru",
        username="stats_ru",
    )
    u2 = await upsert_user(db_session, telegram_id=-9000000402, username="stats_unset")

    m1 = await create_meme(
        db_session,
        user_id=u1.id,
        kind="image",
        file_id="st_img_1",
        is_favorite=True,
    )
    await create_meme(
        db_session,
        user_id=u1.id,
        kind="gif",
        file_id="st_gif_1",
        is_favorite=False,
    )
    col = await create_collection(db_session, u1.id, "StatsCol")
    await add_meme_to_collection(db_session, col.id, m1.id, u1.id)
    await bulk_insert_templates(db_session, [("image", "stats_tpl_1")])

    stats = await get_bot_stats(db_session)
    assert stats.total_users >= 2
    assert stats.active_24h >= 2
    assert stats.total_memes >= 2
    assert stats.memes_by_kind.get("image", 0) >= 1
    assert stats.memes_by_kind.get("gif", 0) >= 1
    assert stats.favorite_memes >= 1
    assert stats.total_collections >= 1
    assert stats.total_collection_items >= 1
    assert stats.active_templates_by_kind.get("image", 0) >= 1

    recent = await list_recent_users(db_session, limit=10)
    tg_ids = {u.telegram_id for u in recent}
    assert u1.telegram_id in tg_ids
    assert u2.telegram_id in tg_ids
    u1_row = next(u for u in recent if u.telegram_id == u1.telegram_id)
    assert u1_row.meme_count == 2
    assert u1_row.favorite_count == 1
    assert u1_row.language == "ru"
