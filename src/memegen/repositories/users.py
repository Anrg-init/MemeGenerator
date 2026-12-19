from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import User


async def upsert_user(
    session: AsyncSession,
    telegram_id: int,
    username: str | None = None,
) -> User:
    """Create a user on first contact or update username and last_seen_at."""
    clean_username = username[:64] if username else None
    stmt = (
        pg_insert(User)
        .values(telegram_id=telegram_id, username=clean_username)
        .on_conflict_do_update(
            index_elements=[User.telegram_id],
            set_={
                "username": clean_username,
                "last_seen_at": func.now(),
            },
        )
        .returning(User)
    )
    result = await session.execute(
        stmt,
        execution_options={"populate_existing": True},
    )
    return result.scalar_one()


async def get_user_id_by_telegram_id(
    session: AsyncSession,
    telegram_id: int,
) -> int | None:
    """Return internal User.id for telegram_id, or None if never registered."""
    stmt = select(User.id).where(User.telegram_id == telegram_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_user_language(
    session: AsyncSession,
    telegram_id: int,
) -> str | None:
    """Return the user's saved language code, or None if unset/unregistered."""
    stmt = select(User.language).where(User.telegram_id == telegram_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def set_user_language(
    session: AsyncSession,
    telegram_id: int,
    language: str,
    username: str | None = None,
) -> User:
    """Persist the user's selected language (creating the user row if needed)."""
    clean_username = username[:64] if username else None
    clean_language = language[:16]
    stmt = (
        pg_insert(User)
        .values(
            telegram_id=telegram_id,
            username=clean_username,
            language=clean_language,
        )
        .on_conflict_do_update(
            index_elements=[User.telegram_id],
            set_={
                "username": clean_username,
                "language": clean_language,
                "last_seen_at": func.now(),
            },
        )
        .returning(User)
    )
    result = await session.execute(
        stmt,
        execution_options={"populate_existing": True},
    )
    return result.scalar_one()
