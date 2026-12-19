"""
Meme bot: database models (SQLAlchemy 2.0, PostgreSQL), MVP version.

Tables: users, memes, templates, collections, collection_items.

How the pieces fit
- `templates`        our ~1000 public blank templates. Shown randomly in the
                     bot as editor input. Users never save them directly.
- `memes`            every finished meme a user makes. `is_favorite = true`
                     means it appears in inline mode (@bot in any chat).
- `collections`      optional named groups with unique names per user.
                     They only organize memes; they do not affect inline.
- `collection_items` which meme is in which collection (many-to-many).

Design rules
- No ORM relationships on purpose: with async SQLAlchemy (asyncpg) implicit
  lazy loads raise errors. Use explicit joins/selects (see queries at the end).
- Cascades are done by the database (ON DELETE CASCADE), not by the ORM.
- Enum-like columns are TEXT + CHECK, so adding a value later is a one-line
  Alembic migration.
- Ownership is stored only on `memes.user_id` and `collections.user_id`.
  `collection_items` has no user_id; ALWAYS insert into it with the ownership
  checked query shown at the end, so users can never link each other's data.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names make Alembic autogenerate and migrations predictable.
# Every CheckConstraint below MUST have a `name=` (the "ck" rule needs it).
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# 'gif' = an animation (GIF converted to MP4, sent with sendAnimation).
# Which inline result class accepts its file_id (CachedGif vs CachedMpeg4Gif)
# must be tested in code. Add 'video' here later (one migration) for video stickers.
KINDS_SQL = "('image', 'gif', 'sticker')"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# --------------------------------------------------------------------------
# users: one row per Telegram user
# --------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    # Internal ID. Every other table points to this.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Real Telegram user ID (can exceed 32 bits, so BIGINT). The bot finds the
    # user by this on every update (inline_query.from_user.id, message.from_user.id).
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    # @username. Optional (not everyone has one) and it can change, so it is not unique.
    username: Mapped[str | None] = mapped_column(String(64))
    # User-selected UI language code (NULL until chosen on first /start).
    language: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # The application updates this on each message (not automatic).
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# --------------------------------------------------------------------------
# memes: every finished meme a user made
# --------------------------------------------------------------------------
class Meme(Base):
    __tablename__ = "memes"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS_SQL}", name="kind_valid"),
        # "my memes" lists, and lookups by user_id (also speeds up user deletion)
        Index("ix_memes_user_created", "user_id", text("created_at DESC")),
        # the inline query: only this user's favorites, newest first
        Index(
            "ix_memes_user_favorite_created",
            "user_id",
            text("created_at DESC"),
            postgresql_where=text("is_favorite"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Owner. Deleting a user deletes their memes.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # image / gif / sticker: decides the send method and the inline result type.
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # Telegram's handle for the finished file. For photos, store the file_id of
    # the LARGEST size in the reply. Works only for the same bot token.
    file_id: Mapped[str] = mapped_column(Text, nullable=False)
    # true = shown in inline mode ("save as favorite").
    is_favorite: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# --------------------------------------------------------------------------
# templates: our public blank templates (shown randomly, used as editor input)
# --------------------------------------------------------------------------
class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (CheckConstraint(f"kind IN {KINDS_SQL}", name="kind_valid"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    # Same meaning as memes.file_id. Unique so one template is not loaded twice.
    file_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    # false hides a template without deleting it.
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


# --------------------------------------------------------------------------
# collections: optional named groups (unique name per user, ignoring case)
# --------------------------------------------------------------------------
class Collection(Base):
    __tablename__ = "collections"
    __table_args__ = (
        # no leading/trailing spaces, 1 to 64 characters
        CheckConstraint(
            "name = btrim(name) AND length(name) BETWEEN 1 AND 64", name="name_valid"
        ),
        # "Funny" and "funny" count as the same name for one user;
        # different users may use the same name.
        Index(
            "uq_collections_user_name_ci",
            "user_id",
            text("lower(name)"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# --------------------------------------------------------------------------
# collection_items: which meme is in which collection
# --------------------------------------------------------------------------
class CollectionItem(Base):
    __tablename__ = "collection_items"
    __table_args__ = (
        # list one collection, newest first
        Index("ix_collection_items_collection_added", "collection_id", text("added_at DESC")),
        # "which collections hold this meme" and fast cascade when a meme is deleted
        Index("ix_collection_items_meme_id", "meme_id"),
    )

    # Deleting a collection deletes only these link rows. The memes stay.
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True
    )
    # Deleting a meme removes it from every collection.
    meme_id: Mapped[int] = mapped_column(
        ForeignKey("memes.id", ondelete="CASCADE"), primary_key=True
    )
    # (collection_id, meme_id) is the primary key: no duplicates in one collection.
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ==========================================================================
# Queries to use in your repository layer
# ==========================================================================
#
# 1) Inline mode (@bot in any chat): the user's favorites, newest first.
#    :tg_id comes from inline_query.from_user.id. If the user has no row yet,
#    answer with the `button` option of answerInlineQuery ("Start the bot").
#
#   SELECT m.id, m.kind, m.file_id
#   FROM memes m
#   JOIN users u ON u.id = m.user_id
#   WHERE u.telegram_id = :tg_id AND m.is_favorite
#   ORDER BY m.created_at DESC
#   LIMIT 50 OFFSET :offset;
#
# 2) Favorite button (toggle):
#
#   UPDATE memes SET is_favorite = NOT is_favorite
#   WHERE id = :meme_id AND user_id = :uid;
#
# 3) Add a meme to a collection. This version checks that BOTH rows belong to
#    the same user (callback data must never be trusted). 0 rows = refused.
#
#   INSERT INTO collection_items (collection_id, meme_id)
#   SELECT c.id, m.id
#   FROM collections c, memes m
#   WHERE c.id = :cid AND m.id = :mid
#     AND c.user_id = :uid AND m.user_id = :uid
#   ON CONFLICT DO NOTHING;
#
# 4) Memes of one collection, newest first:
#
#   SELECT m.id, m.kind, m.file_id
#   FROM collection_items ci
#   JOIN collections c ON c.id = ci.collection_id
#   JOIN memes m ON m.id = ci.meme_id
#   WHERE c.id = :cid AND c.user_id = :uid
#   ORDER BY ci.added_at DESC;
#
# 5) Random template (fine for ~1000 rows):
#
#   SELECT id, kind, file_id FROM templates
#   WHERE is_active ORDER BY random() LIMIT 1;
#
# 6) Optional cleanup job: memes nobody kept.
#
#   DELETE FROM memes
#   WHERE NOT is_favorite
#     AND created_at < now() - interval '7 days'
#     AND NOT EXISTS (SELECT 1 FROM collection_items ci WHERE ci.meme_id = memes.id);
