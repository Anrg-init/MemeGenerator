from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from memegen.db.models import Template

TEMPLATE_KINDS = frozenset({"image", "gif"})


async def list_active_template_ids(
    session: AsyncSession,
    *,
    kind: str,
) -> list[int]:
    """Return all active template IDs for a given kind (`image` or `gif`)."""
    if kind not in TEMPLATE_KINDS:
        raise ValueError(f"Unsupported template kind: {kind!r}")

    stmt = (
        select(Template.id)
        .where(Template.is_active.is_(True), Template.kind == kind)
        .order_by(Template.id.asc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_active_template(
    session: AsyncSession,
    template_id: int,
) -> Template | None:
    """Fetch a single active template by ID."""
    stmt = select(Template).where(
        Template.id == template_id,
        Template.is_active.is_(True),
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_random_active_template(
    session: AsyncSession,
    *,
    kind: str | None = None,
    exclude_id: int | None = None,
) -> Template | None:
    """Fetch one random active template, optionally filtered by kind."""
    if kind is not None and kind not in TEMPLATE_KINDS:
        raise ValueError(f"Unsupported template kind: {kind!r}")

    stmt = select(Template).where(Template.is_active.is_(True))
    if kind is not None:
        stmt = stmt.where(Template.kind == kind)
    if exclude_id is not None:
        stmt = stmt.where(Template.id != exclude_id)

    result = await session.execute(stmt.order_by(func.random()).limit(1))
    template = result.scalar_one_or_none()

    if template is None and exclude_id is not None:
        fallback = select(Template).where(Template.is_active.is_(True))
        if kind is not None:
            fallback = fallback.where(Template.kind == kind)
        result = await session.execute(fallback.order_by(func.random()).limit(1))
        template = result.scalar_one_or_none()

    return template


async def bulk_insert_templates(
    session: AsyncSession,
    items: Sequence[tuple[str, str]],
) -> int:
    """Insert `(kind, file_id)` templates, ignoring duplicate file_ids."""
    if not items:
        return 0

    rows: list[dict[str, str]] = []
    for kind, file_id in items:
        if kind not in TEMPLATE_KINDS:
            raise ValueError(f"Unsupported template kind: {kind!r}")
        rows.append({"kind": kind, "file_id": file_id})

    stmt = (
        pg_insert(Template)
        .values(rows)
        .on_conflict_do_nothing(index_elements=[Template.file_id])
    )
    result = await session.execute(stmt)
    return int(result.rowcount or 0)


async def count_active_templates(
    session: AsyncSession,
    *,
    kind: str | None = None,
) -> int:
    """Count active templates, optionally filtered by kind."""
    if kind is not None and kind not in TEMPLATE_KINDS:
        raise ValueError(f"Unsupported template kind: {kind!r}")

    stmt = select(func.count()).select_from(Template).where(Template.is_active.is_(True))
    if kind is not None:
        stmt = stmt.where(Template.kind == kind)

    result = await session.execute(stmt)
    return int(result.scalar_one() or 0)
