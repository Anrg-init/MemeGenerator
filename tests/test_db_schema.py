from __future__ import annotations

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.models import Collection, CollectionItem, Meme, Template, User
from memegen.db.session import dispose_engine, get_engine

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


async def test_tables_indexes_and_constraints_exist(db_session: AsyncSession) -> None:
    tables_res = await db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' ORDER BY tablename"
        )
    )
    tables = set(tables_res.scalars().all())
    assert {
        "alembic_version",
        "collection_items",
        "collections",
        "memes",
        "templates",
        "users",
    }.issubset(tables)

    indexes_res = await db_session.execute(
        text(
            "SELECT indexname FROM pg_indexes "
            "WHERE schemaname = 'public'"
        )
    )
    indexes = set(indexes_res.scalars().all())
    assert {
        "uq_collections_user_name_ci",
        "ix_memes_user_created",
        "ix_memes_user_favorite_created",
        "ix_collection_items_collection_added",
        "ix_collection_items_meme_id",
    }.issubset(indexes)

    checks_res = await db_session.execute(
        text(
            "SELECT conname FROM pg_constraint "
            "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
        )
    )
    checks = set(checks_res.scalars().all())
    assert {
        "ck_templates_kind_valid",
        "ck_memes_kind_valid",
        "ck_collections_name_valid",
    }.issubset(checks)


async def test_schema_constraints_ownership_and_cascade(db_session: AsyncSession) -> None:
    # 1. Create two users (using high negative telegram_ids so they never collide)
    u1_res = await db_session.execute(
        insert(User)
        .values(telegram_id=-9000000001, username="test_user_1")
        .returning(User.id)
    )
    uid1 = u1_res.scalar_one()

    u2_res = await db_session.execute(
        insert(User)
        .values(telegram_id=-9000000002, username="test_user_2")
        .returning(User.id)
    )
    uid2 = u2_res.scalar_one()

    # 2. Invalid meme kind must fail check constraint
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                insert(Meme).values(user_id=uid1, kind="video", file_id="bad_file")
            )

    # 3. Valid meme + toggle favorite + inline query
    m_res = await db_session.execute(
        insert(Meme)
        .values(user_id=uid1, kind="image", file_id="file_img_1")
        .returning(Meme.id, Meme.is_favorite)
    )
    meme_id, is_fav = m_res.one()
    assert is_fav is False

    await db_session.execute(
        update(Meme)
        .where(Meme.id == meme_id, Meme.user_id == uid1)
        .values(is_favorite=~Meme.is_favorite)
    )

    inline_res = await db_session.execute(
        select(Meme.id, Meme.kind, Meme.file_id)
        .join(User, User.id == Meme.user_id)
        .where(User.telegram_id == -9000000001, Meme.is_favorite.is_(True))
        .order_by(Meme.created_at.desc())
        .limit(50)
    )
    assert inline_res.all() == [(meme_id, "image", "file_img_1")]

    # 4. Collection name rules: leading spaces disallowed, case-insensitive unique per user
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(insert(Collection).values(user_id=uid1, name=" Funny"))

    c_res = await db_session.execute(
        insert(Collection).values(user_id=uid1, name="Funny").returning(Collection.id)
    )
    cid1 = c_res.scalar_one()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(insert(Collection).values(user_id=uid1, name="funny"))

    # Different user CAN use the same collection name
    c2_res = await db_session.execute(
        insert(Collection).values(user_id=uid2, name="funny").returning(Collection.id)
    )
    cid2 = c2_res.scalar_one()

    # 5. Ownership-checked insert into collection_items
    cross_user_insert = await db_session.execute(
        text(
            "INSERT INTO collection_items (collection_id, meme_id) "
            "SELECT c.id, m.id FROM collections c, memes m "
            "WHERE c.id = :cid AND m.id = :mid "
            "AND c.user_id = :uid AND m.user_id = :uid "
            "ON CONFLICT DO NOTHING"
        ),
        {"cid": cid2, "mid": meme_id, "uid": uid1},
    )
    assert cross_user_insert.rowcount == 0

    owner_insert = await db_session.execute(
        text(
            "INSERT INTO collection_items (collection_id, meme_id) "
            "SELECT c.id, m.id FROM collections c, memes m "
            "WHERE c.id = :cid AND m.id = :mid "
            "AND c.user_id = :uid AND m.user_id = :uid "
            "ON CONFLICT DO NOTHING"
        ),
        {"cid": cid1, "mid": meme_id, "uid": uid1},
    )
    assert owner_insert.rowcount == 1

    # 6. Template unique file_id check
    await db_session.execute(
        insert(Template).values(kind="sticker", file_id="tmpl_sticker_test")
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                insert(Template).values(kind="sticker", file_id="tmpl_sticker_test")
            )

    # 7. ON DELETE CASCADE removes memes, collections, and collection_items
    await db_session.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": uid1})
    leftover_memes = await db_session.execute(
        select(Meme.id).where(Meme.user_id == uid1)
    )
    assert leftover_memes.all() == []
    leftover_items = await db_session.execute(
        select(CollectionItem.collection_id).where(CollectionItem.collection_id == cid1)
    )
    assert leftover_items.all() == []
