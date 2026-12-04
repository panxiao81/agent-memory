from pathlib import Path

from yoyo import get_backend, read_migrations

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def migrate(database_url: str) -> int:
    """Apply outstanding schema migrations; returns how many were applied.

    Takes a libpq URL (``postgresql://...``). Run it against the database
    directly, not through PgBouncer: DDL and yoyo's lock need a real session.
    """
    backend = get_backend(_yoyo_url(database_url))
    migrations = read_migrations(str(MIGRATIONS_DIR))
    try:
        with backend.lock():
            to_apply = backend.to_apply(migrations)
            if to_apply:
                backend.apply_migrations(to_apply)
        return len(to_apply)
    finally:
        backend.connection.close()


def _yoyo_url(database_url: str) -> str:
    scheme, sep, rest = database_url.partition("://")
    if not sep or scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
        raise ValueError(f"expected a postgresql:// URL, got scheme {scheme!r}")
    return f"postgresql+psycopg://{rest}"
