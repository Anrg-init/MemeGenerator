from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.session import dispose_engine, get_engine
from memegen.repositories.memes import (
    create_meme,
    get_user_meme,
    is_file_favorited,
    list_favorite_memes,
    list_favorite_memes_by_telegram_id,
    toggle_favorite_by_file_id,
    toggle_meme_favorite,
)
from memegen.repositories.users import get_user_id_by_telegram_id, upsert_user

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


async def test_create_meme_persists_image_meme(db_session: AsyncSession) -> None:
    user = await upsert_user(db_session, telegram_id=-9000000123, username="meme_maker")
    other = await upsert_user(db_session, telegram_id=-9000000124, username="other_user")
    meme = await create_meme(
        db_session,
        user_id=user.id,
        kind="image",
        file_id="tg_final_image_file_id",
    )

    assert meme.id is not None
    assert meme.user_id == user.id
    assert meme.kind == "image"
    assert meme.file_id == "tg_final_image_file_id"
    assert meme.is_favorite is False

    assert await get_user_meme(db_session, meme_id=meme.id, user_id=other.id) is None
    assert await get_user_meme(db_session, meme_id=meme.id, user_id=user.id) is not None

    assert await toggle_meme_favorite(db_session, meme_id=meme.id, user_id=other.id) is None
    assert await toggle_meme_favorite(db_session, meme_id=meme.id, user_id=user.id) is True
    assert await toggle_meme_favorite(db_session, meme_id=meme.id, user_id=user.id) is False


async def test_list_favorite_memes_isolates_user_and_paginates(
    db_session: AsyncSession,
) -> None:
    assert await get_user_id_by_telegram_id(db_session, -9999999999) is None

    u1 = await upsert_user(db_session, telegram_id=-9000000201, username="fav_user_1")
    u2 = await upsert_user(db_session, telegram_id=-9000000202, username="fav_user_2")
    assert await get_user_id_by_telegram_id(db_session, -9000000201) == u1.id

    m1 = await create_meme(db_session, user_id=u1.id, kind="image", file_id="f1", is_favorite=True)
    await create_meme(db_session, user_id=u1.id, kind="image", file_id="f_not_fav", is_favorite=False)
    m2 = await create_meme(db_session, user_id=u1.id, kind="gif", file_id="f2", is_favorite=True)
    m3 = await create_meme(db_session, user_id=u1.id, kind="sticker", file_id="f3", is_favorite=True)
    await create_meme(db_session, user_id=u2.id, kind="image", file_id="other_fav", is_favorite=True)

    page1, has_more1 = await list_favorite_memes(db_session, user_id=u1.id, offset=0, limit=2)
    assert has_more1 is True
    assert page1 == [(m3.id, "sticker", "f3"), (m2.id, "gif", "f2")]

    page2, has_more2 = await list_favorite_memes(db_session, user_id=u1.id, offset=2, limit=2)
    assert has_more2 is False
    assert page2 == [(m1.id, "image", "f1")]

    tg_page1, tg_more1 = await list_favorite_memes_by_telegram_id(
        db_session,
        telegram_id=-9000000201,
        offset=0,
        limit=2,
    )
    assert tg_more1 is True
    assert tg_page1 == [(m3.id, "sticker", "f3"), (m2.id, "gif", "f2")]


async def test_toggle_favorite_by_file_id_creates_and_toggles(
    db_session: AsyncSession,
) -> None:
    user = await upsert_user(db_session, telegram_id=-9000000203, username="tpl_fav")

    assert (
        await is_file_favorited(
            db_session,
            telegram_id=user.telegram_id,
            file_id="tpl_shared_file",
        )
        is False
    )

    assert (
        await toggle_favorite_by_file_id(
            db_session,
            user_id=user.id,
            kind="image",
            file_id="tpl_shared_file",
        )
        is True
    )
    assert (
        await is_file_favorited(
            db_session,
            telegram_id=user.telegram_id,
            file_id="tpl_shared_file",
        )
        is True
    )

    assert (
        await toggle_favorite_by_file_id(
            db_session,
            user_id=user.id,
            kind="image",
            file_id="tpl_shared_file",
        )
        is False
    )
