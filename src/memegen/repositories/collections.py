from __future__ import annotations

from sqlalchemy import delete, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import Collection, CollectionItem, Meme


class CollectionValidationError(ValueError):
    """Raised when a collection name fails validation."""


class CollectionDuplicateError(ValueError):
    """Raised when the user already has a collection with the same name (case-insensitive)."""


def normalize_collection_name(raw_name: str) -> str:
    """Trim whitespace and enforce 1..64 character length."""
    cleaned = raw_name.strip()
    if not cleaned or len(cleaned) > 64:
        raise CollectionValidationError("Collection name must be between 1 and 64 characters.")
    return cleaned


async def list_user_collections(
    session: AsyncSession,
    user_id: int,
) -> list[Collection]:
    """Return all collections owned by user_id, newest first."""
    stmt = (
        select(Collection)
        .where(Collection.user_id == user_id)
        .order_by(Collection.created_at.desc(), Collection.id.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_user_collection(
    session: AsyncSession,
    collection_id: int,
    user_id: int,
) -> Collection | None:
    """Fetch a collection only if it belongs to user_id."""
    stmt = select(Collection).where(
        Collection.id == collection_id,
        Collection.user_id == user_id,
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def create_collection(
    session: AsyncSession,
    user_id: int,
    raw_name: str,
) -> Collection:
    """Create a new collection for user_id, enforcing trim, length, and CI uniqueness."""
    name = normalize_collection_name(raw_name)
    stmt = (
        insert(Collection)
        .values(user_id=user_id, name=name)
        .returning(Collection)
    )
    try:
        async with session.begin_nested():
            result = await session.execute(stmt)
            return result.scalar_one()
    except IntegrityError as exc:
        raise CollectionDuplicateError(
            f"You already have a collection named '{name}'."
        ) from exc


async def list_meme_collection_ids(
    session: AsyncSession,
    meme_id: int,
    user_id: int,
) -> set[int]:
    """Return IDs of user_id's collections that currently contain meme_id."""
    stmt = (
        select(CollectionItem.collection_id)
        .join(Collection, Collection.id == CollectionItem.collection_id)
        .where(CollectionItem.meme_id == meme_id, Collection.user_id == user_id)
    )
    result = await session.execute(stmt)
    return set(result.scalars().all())


async def add_meme_to_collection(
    session: AsyncSession,
    collection_id: int,
    meme_id: int,
    user_id: int,
) -> bool:
    """Ownership-checked insert into collection_items (models.py query #3).

    Returns True if a new link was inserted, False if already present or unauthorized.
    """
    result = await session.execute(
        text(
            "INSERT INTO collection_items (collection_id, meme_id) "
            "SELECT c.id, m.id "
            "FROM collections c, memes m "
            "WHERE c.id = :cid AND m.id = :mid "
            "AND c.user_id = :uid AND m.user_id = :uid "
            "ON CONFLICT DO NOTHING"
        ),
        {"cid": collection_id, "mid": meme_id, "uid": user_id},
    )
    return (result.rowcount or 0) > 0


async def remove_meme_from_collection(
    session: AsyncSession,
    collection_id: int,
    meme_id: int,
    user_id: int,
) -> bool:
    """Remove meme_id from collection_id only if collection_id belongs to user_id."""
    stmt = (
        delete(CollectionItem)
        .where(
            CollectionItem.collection_id == collection_id,
            CollectionItem.meme_id == meme_id,
            CollectionItem.collection_id.in_(
                select(Collection.id).where(
                    Collection.id == collection_id,
                    Collection.user_id == user_id,
                )
            ),
        )
    )
    result = await session.execute(stmt)
    return (result.rowcount or 0) > 0


async def list_collection_memes(
    session: AsyncSession,
    collection_id: int,
    user_id: int,
    *,
    offset: int = 0,
    limit: int = 5,
) -> tuple[list[tuple[int, str, str, bool]], bool]:
    """Return ([(meme_id, kind, file_id, is_favorite), ...], has_more) for one owned collection."""
    stmt = (
        select(Meme.id, Meme.kind, Meme.file_id, Meme.is_favorite)
        .join(CollectionItem, CollectionItem.meme_id == Meme.id)
        .join(Collection, Collection.id == CollectionItem.collection_id)
        .where(Collection.id == collection_id, Collection.user_id == user_id)
        .order_by(CollectionItem.added_at.desc(), Meme.id.desc())
        .limit(limit + 1)
        .offset(offset)
    )
    result = await session.execute(stmt)
    rows = [(row.id, row.kind, row.file_id, bool(row.is_favorite)) for row in result.all()]
    has_more = len(rows) > limit
    return rows[:limit], has_more


async def delete_user_collection(
    session: AsyncSession,
    collection_id: int,
    user_id: int,
) -> bool:
    """Delete a collection owned by user_id (memes remain intact)."""
    stmt = delete(Collection).where(
        Collection.id == collection_id,
        Collection.user_id == user_id,
    )
    result = await session.execute(stmt)
    return (result.rowcount or 0) > 0
