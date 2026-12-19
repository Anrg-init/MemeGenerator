from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.session import dispose_engine, get_engine
from memegen.repositories.users import (
    get_user_language,
    set_user_language,
    upsert_user,
)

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


async def test_upsert_user_creates_and_updates(db_session: AsyncSession) -> None:
    u1 = await upsert_user(db_session, telegram_id=-9000000099, username="alice")
    assert u1.telegram_id == -9000000099
    assert u1.username == "alice"

    u2 = await upsert_user(db_session, telegram_id=-9000000099, username="alice_new")
    assert u2.id == u1.id
    assert u2.username == "alice_new"
    assert u2.last_seen_at >= u1.last_seen_at

    u3 = await upsert_user(db_session, telegram_id=-9000000099, username=None)
    assert u3.id == u1.id
    assert u3.username is None
    assert await get_user_language(db_session, -9000000099) is None

    u4 = await set_user_language(
        db_session,
        telegram_id=-9000000099,
        language="ru",
        username="alice_ru",
    )
    assert u4.id == u1.id
    assert u4.language == "ru"
    assert await get_user_language(db_session, -9000000099) == "ru"
