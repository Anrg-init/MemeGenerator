from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import Collection, CollectionItem, Meme, Template, User


@dataclass(frozen=True, slots=True)
class BotStats:
    """Aggregated bot usage statistics read from existing database tables."""

    total_users: int
    active_24h: int
    active_7d: int
    new_24h: int
    new_7d: int
    language_counts: list[tuple[str | None, int]]
    total_memes: int
    memes_24h: int
    memes_7d: int
    favorite_memes: int
    memes_by_kind: dict[str, int]
    memes_24h_by_kind: dict[str, int]
    total_collections: int
    total_collection_items: int
    active_templates_by_kind: dict[str, int]


@dataclass(frozen=True, slots=True)
class RecentUserRow:
    """Per-user summary for the admin recent users view."""

    telegram_id: int
    username: str | None
    language: str | None
    meme_count: int
    favorite_count: int
    last_seen_at: datetime
    created_at: datetime


async def get_bot_stats(session: AsyncSession) -> BotStats:
    """Compute user, meme, language, collection, and template metrics."""
    now = datetime.now(timezone.utc)
    since_24h = now - timedelta(hours=24)
    since_7d = now - timedelta(days=7)

    user_row = (
        await session.execute(
            select(
                func.count(User.id).label("total_users"),
                func.count(User.id).filter(User.last_seen_at >= since_24h).label("active_24h"),
                func.count(User.id).filter(User.last_seen_at >= since_7d).label("active_7d"),
                func.count(User.id).filter(User.created_at >= since_24h).label("new_24h"),
                func.count(User.id).filter(User.created_at >= since_7d).label("new_7d"),
            )
        )
    ).one()

    lang_rows = (
        await session.execute(
            select(User.language, func.count(User.id).label("cnt"))
            .group_by(User.language)
            .order_by(func.count(User.id).desc())
        )
    ).all()
    language_counts = [(row.language, int(row.cnt)) for row in lang_rows]

    meme_row = (
        await session.execute(
            select(
                func.count(Meme.id).label("total_memes"),
                func.count(Meme.id).filter(Meme.created_at >= since_24h).label("memes_24h"),
                func.count(Meme.id).filter(Meme.created_at >= since_7d).label("memes_7d"),
                func.count(Meme.id).filter(Meme.is_favorite.is_(True)).label("favorite_memes"),
            )
        )
    ).one()

    kind_rows = (
        await session.execute(
            select(
                Meme.kind,
                func.count(Meme.id).label("total_cnt"),
                func.count(Meme.id).filter(Meme.created_at >= since_24h).label("cnt_24h"),
            ).group_by(Meme.kind)
        )
    ).all()
    memes_by_kind = {str(r.kind): int(r.total_cnt) for r in kind_rows}
    memes_24h_by_kind = {str(r.kind): int(r.cnt_24h) for r in kind_rows}

    total_collections = int(
        (await session.execute(select(func.count(Collection.id)))).scalar_one() or 0
    )
    total_collection_items = int(
        (await session.execute(select(func.count()).select_from(CollectionItem))).scalar_one()
        or 0
    )

    tpl_rows = (
        await session.execute(
            select(Template.kind, func.count(Template.id).label("cnt"))
            .where(Template.is_active.is_(True))
            .group_by(Template.kind)
        )
    ).all()
    active_templates_by_kind = {str(r.kind): int(r.cnt) for r in tpl_rows}

    return BotStats(
        total_users=int(user_row.total_users or 0),
        active_24h=int(user_row.active_24h or 0),
        active_7d=int(user_row.active_7d or 0),
        new_24h=int(user_row.new_24h or 0),
        new_7d=int(user_row.new_7d or 0),
        language_counts=language_counts,
        total_memes=int(meme_row.total_memes or 0),
        memes_24h=int(meme_row.memes_24h or 0),
        memes_7d=int(meme_row.memes_7d or 0),
        favorite_memes=int(meme_row.favorite_memes or 0),
        memes_by_kind=memes_by_kind,
        memes_24h_by_kind=memes_24h_by_kind,
        total_collections=total_collections,
        total_collection_items=total_collection_items,
        active_templates_by_kind=active_templates_by_kind,
    )


async def list_recent_users(
    session: AsyncSession,
    *,
    limit: int = 10,
) -> list[RecentUserRow]:
    """Return the most recently active users with their meme & favorite counts."""
    stmt = (
        select(
            User.telegram_id,
            User.username,
            User.language,
            User.last_seen_at,
            User.created_at,
            func.count(Meme.id).label("meme_count"),
            func.count(Meme.id).filter(Meme.is_favorite.is_(True)).label("favorite_count"),
        )
        .outerjoin(Meme, Meme.user_id == User.id)
        .group_by(User.id)
        .order_by(User.last_seen_at.desc(), User.id.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [
        RecentUserRow(
            telegram_id=int(r.telegram_id),
            username=r.username,
            language=r.language,
            meme_count=int(r.meme_count or 0),
            favorite_count=int(r.favorite_count or 0),
            last_seen_at=r.last_seen_at,
            created_at=r.created_at,
        )
        for r in rows
    ]
