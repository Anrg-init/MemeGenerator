from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_asyncpg_url(raw_url: str) -> tuple[str, dict[str, object]]:
    """Normalize a PostgreSQL URL for SQLAlchemy + asyncpg and extract connect_args.

    Supabase connection strings typically use `postgresql://` and `?sslmode=require`,
    neither of which asyncpg accepts directly as-is.
    """
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url.removeprefix("postgres://")
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url.removeprefix("postgresql://")

    parts = urlsplit(url)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)

    connect_args: dict[str, object] = {}
    filtered_pairs: list[tuple[str, str]] = []
    for key, value in query_pairs:
        if key == "sslmode":
            if value:
                connect_args["ssl"] = value
        else:
            filtered_pairs.append((key, value))

    clean_url = urlunsplit(parts._replace(query=urlencode(filtered_pairs)))
    return clean_url, connect_args


def parse_admin_ids(raw_ids: str) -> frozenset[int]:
    """Parse comma-separated Telegram user IDs into a frozenset of ints."""
    ids: set[int] = set()
    for token in raw_ids.split(","):
        cleaned = token.strip()
        if not cleaned:
            continue
        ids.add(int(cleaned))
    return frozenset(ids)


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = ""
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10
    # Disabling asyncpg statement cache avoids DuplicatePreparedStatementError
    # when connecting through Supabase Supavisor / PgBouncer poolers.
    db_statement_cache_size: int = 0

    bot_token: str = ""
    template_seed_chat_id: int | None = None
    admin_telegram_ids: str = ""
    tutorial_video_file_id: str = ""

    @property
    def admin_ids(self) -> frozenset[int]:
        """Return configured admin Telegram user IDs."""
        return parse_admin_ids(self.admin_telegram_ids)

    @property
    def async_database_url_and_args(self) -> tuple[str, dict[str, object]]:
        """Return (sqlalchemy_async_url, asyncpg_connect_args)."""
        if not self.database_url:
            raise ValueError("DATABASE_URL is not configured. Set it in .env.")
        clean_url, connect_args = normalize_asyncpg_url(self.database_url)
        connect_args["statement_cache_size"] = self.db_statement_cache_size
        return clean_url, connect_args


settings = Settings()
