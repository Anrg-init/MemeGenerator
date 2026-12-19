from __future__ import annotations

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import Meme, User


async def create_meme(
    session: AsyncSession,
    user_id: int,
    kind: str,
    file_id: str,
    is_favorite: bool = False,
) -> Meme:
    """Persist a finished meme record and return it."""
    stmt = (
        insert(Meme)
        .values(
            user_id=user_id,
            kind=kind,
            file_id=file_id,
            is_favorite=is_favorite,
        )
        .returning(Meme)
    )
    result = await session.execute(stmt)
    return result.scalar_one()


async def get_user_meme(
    session: AsyncSession,
    meme_id: int,
    user_id: int,
) -> Meme | None:
    """Fetch a meme only if it belongs to user_id."""
    stmt = select(Meme).where(Meme.id == meme_id, Meme.user_id == user_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def toggle_meme_favorite(
    session: AsyncSession,
    meme_id: int,
    user_id: int,
) -> bool | None:
    """Toggle is_favorite for an owned meme and return the new flag, or None if not found."""
    stmt = (
        update(Meme)
        .where(Meme.id == meme_id, Meme.user_id == user_id)
        .values(is_favorite=~Meme.is_favorite)
        .returning(Meme.is_favorite)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()



async def list_favorite_memes(
    session: AsyncSession,
    user_id: int,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[tuple[int, str, str]], bool]:
    """Return ([(id, kind, file_id), ...], has_more) for a user's favorites, newest first."""
    stmt = (
        select(Meme.id, Meme.kind, Meme.file_id)
        .where(Meme.user_id == user_id, Meme.is_favorite.is_(True))
        .order_by(Meme.created_at.desc(), Meme.id.desc())
        .limit(limit + 1)
        .offset(offset)
    )
    result = await session.execute(stmt)
    rows = [(row.id, row.kind, row.file_id) for row in result.all()]
    has_more = len(rows) > limit
    return rows[:limit], has_more


async def is_file_favorited(
    session: AsyncSession,
    *,
    telegram_id: int,
    file_id: str,
) -> bool:
    """Return True if the user currently has a favorite meme with this file_id."""
    stmt = (
        select(Meme.id)
        .join(User, User.id == Meme.user_id)
        .where(
            User.telegram_id == telegram_id,
            Meme.file_id == file_id,
            Meme.is_favorite.is_(True),
        )
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def toggle_favorite_by_file_id(
    session: AsyncSession,
    *,
    user_id: int,
    kind: str,
    file_id: str,
) -> bool:
    """Toggle favorite for an existing meme with `file_id`, or create one as favorite."""
    existing_stmt = (
        select(Meme.id)
        .where(Meme.user_id == user_id, Meme.file_id == file_id)
        .order_by(Meme.id.desc())
        .limit(1)
    )
    existing_id = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing_id is not None:
        toggled = await toggle_meme_favorite(session, meme_id=existing_id, user_id=user_id)
        return bool(toggled)

    meme = await create_meme(
        session,
        user_id=user_id,
        kind=kind,
        file_id=file_id,
        is_favorite=True,
    )
    return bool(meme.is_favorite)


async def list_favorite_memes_by_telegram_id(
    session: AsyncSession,
    telegram_id: int,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[tuple[int, str, str]], bool]:
    """Single-query inline favorites lookup by Telegram ID, newest first."""
    stmt = (
        select(Meme.id, Meme.kind, Meme.file_id)
        .join(User, User.id == Meme.user_id)
        .where(User.telegram_id == telegram_id, Meme.is_favorite.is_(True))
        .order_by(Meme.created_at.desc(), Meme.id.desc())
        .limit(limit + 1)
        .offset(offset)
    )
    result = await session.execute(stmt)
    rows = [(row.id, row.kind, row.file_id) for row in result.all()]
    has_more = len(rows) > limit
    return rows[:limit], has_more


async def is_file_favorited(
    session: AsyncSession,
    *,
    telegram_id: int,
    file_id: str,
) -> bool:
    """Return True if the user currently has a favorite meme with this file_id."""
    stmt = (
        select(Meme.id)
        .join(User, User.id == Meme.user_id)
        .where(
            User.telegram_id == telegram_id,
            Meme.file_id == file_id,
            Meme.is_favorite.is_(True),
        )
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none() is not None


async def toggle_favorite_by_file_id(
    session: AsyncSession,
    *,
    user_id: int,
    kind: str,
    file_id: str,
) -> bool:
    """Toggle favorite for an existing meme with `file_id`, or create one as favorite."""
    existing_stmt = (
        select(Meme.id)
        .where(Meme.user_id == user_id, Meme.file_id == file_id)
        .order_by(Meme.id.desc())
        .limit(1)
    )
    existing_id = (await session.execute(existing_stmt)).scalar_one_or_none()
    if existing_id is not None:
        toggled = await toggle_meme_favorite(session, meme_id=existing_id, user_id=user_id)
        return bool(toggled)

    meme = await create_meme(
        session,
        user_id=user_id,
        kind=kind,
        file_id=file_id,
        is_favorite=True,
    )
    return bool(meme.is_favorite)
