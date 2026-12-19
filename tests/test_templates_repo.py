from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.config import settings
from memegen.db.models import Template
from memegen.db.session import dispose_engine, get_engine
from memegen.repositories.templates import (
    bulk_insert_templates,
    count_active_templates,
    get_active_template,
    get_random_active_template,
    list_active_template_ids,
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


async def test_templates_repository_queries_and_bulk_insert(
    db_session: AsyncSession,
) -> None:
    inserted = await bulk_insert_templates(
        db_session,
        [
            ("image", "test_tpl_img_1"),
            ("image", "test_tpl_img_2"),
            ("gif", "test_tpl_gif_1"),
            ("image", "test_tpl_img_1"),  # duplicate ignored
        ],
    )
    assert inserted == 3

    inactive = Template(kind="image", file_id="test_tpl_inactive", is_active=False)
    db_session.add(inactive)
    await db_session.flush()

    image_ids = await list_active_template_ids(db_session, kind="image")
    gif_ids = await list_active_template_ids(db_session, kind="gif")

    assert len(image_ids) >= 2
    assert len(gif_ids) >= 1
    assert inactive.id not in image_ids
    assert await get_active_template(db_session, inactive.id) is None

    first = await get_active_template(db_session, image_ids[0])
    assert first is not None
    assert first.kind == "image"

    rand_other = await get_random_active_template(
        db_session, kind="image", exclude_id=first.id
    )
    assert rand_other is not None
    assert rand_other.id != first.id

    assert await count_active_templates(db_session, kind="image") == len(image_ids)
    assert await count_active_templates(db_session, kind="gif") == len(gif_ids)
