from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.session import dispose_engine, get_engine
from memegen.repositories.collections import (
    CollectionDuplicateError,
    CollectionValidationError,
    add_meme_to_collection,
    create_collection,
    delete_user_collection,
    get_user_collection,
    list_collection_memes,
    list_meme_collection_ids,
    list_user_collections,
    remove_meme_from_collection,
)
from memegen.repositories.memes import create_meme, get_user_meme
from memegen.repositories.users import upsert_user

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


async def test_collections_repository_crud_ownership_and_cascade(
    db_session: AsyncSession,
) -> None:
    u1 = await upsert_user(db_session, telegram_id=-9000000301, username="col_u1")
    u2 = await upsert_user(db_session, telegram_id=-9000000302, username="col_u2")

    with pytest.raises(CollectionValidationError):
        await create_collection(db_session, u1.id, "   ")

    c1 = await create_collection(db_session, u1.id, "  Funny  ")
    assert c1.name == "Funny"

    with pytest.raises(CollectionDuplicateError):
        await create_collection(db_session, u1.id, "funny")

    # Another user can reuse the same name
    c2 = await create_collection(db_session, u2.id, "funny")
    assert c2.id != c1.id

    m1 = await create_meme(db_session, user_id=u1.id, kind="image", file_id="col_img_1")
    m2 = await create_meme(db_session, user_id=u1.id, kind="gif", file_id="col_gif_2")

    # Ownership check prevents cross-user linking
    assert await add_meme_to_collection(db_session, c2.id, m1.id, u1.id) is False
    assert await add_meme_to_collection(db_session, c1.id, m1.id, u2.id) is False

    assert await add_meme_to_collection(db_session, c1.id, m1.id, u1.id) is True
    assert await add_meme_to_collection(db_session, c1.id, m1.id, u1.id) is False
    assert await add_meme_to_collection(db_session, c1.id, m2.id, u1.id) is True

    assert await list_meme_collection_ids(db_session, m1.id, u1.id) == {c1.id}
    assert await list_meme_collection_ids(db_session, m1.id, u2.id) == set()

    cols = await list_user_collections(db_session, u1.id)
    assert [c.id for c in cols] == [c1.id]

    items, has_more = await list_collection_memes(db_session, c1.id, u1.id, limit=1)
    assert has_more is True
    assert items == [(m2.id, "gif", "col_gif_2", False)]

    assert await remove_meme_from_collection(db_session, c1.id, m2.id, u1.id) is True
    items_after, _ = await list_collection_memes(db_session, c1.id, u1.id, limit=5)
    assert items_after == [(m1.id, "image", "col_img_1", False)]

    # Deleting collection keeps memes intact
    assert await delete_user_collection(db_session, c1.id, u2.id) is False
    assert await delete_user_collection(db_session, c1.id, u1.id) is True
    assert await get_user_collection(db_session, c1.id, u1.id) is None
    assert await get_user_meme(db_session, m1.id, u1.id) is not None
