from memegen.config import normalize_asyncpg_url


def test_normalize_postgresql_url_with_sslmode() -> None:
    url, args = normalize_asyncpg_url(
        "postgresql://user:pass@db.example.supabase.co:5432/postgres?sslmode=require"
    )
    assert url == "postgresql+asyncpg://user:pass@db.example.supabase.co:5432/postgres"
    assert args == {"ssl": "require"}


def test_normalize_postgres_scheme_preserves_other_query_params() -> None:
    url, args = normalize_asyncpg_url(
        "postgres://user:pass@localhost:5432/memegen?sslmode=disable&application_name=bot"
    )
    assert url == "postgresql+asyncpg://user:pass@localhost:5432/memegen?application_name=bot"
    assert args == {"ssl": "disable"}


def test_normalize_already_asyncpg_url() -> None:
    url, args = normalize_asyncpg_url(
        "postgresql+asyncpg://user:pass@localhost:5432/memegen"
    )
    assert url == "postgresql+asyncpg://user:pass@localhost:5432/memegen"
    assert args == {}
