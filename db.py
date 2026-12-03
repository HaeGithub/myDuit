"""Database connection helper for Supabase PostgreSQL."""

from contextlib import contextmanager
import os

from dotenv import load_dotenv
import psycopg2
import psycopg2.extras

# Load environment variables from .env if present
load_dotenv()


class DatabaseUnavailableError(Exception):
    """Raised when the database cannot be reached."""


def get_database_url(override_url=None):
    """Return the PostgreSQL connection string from config/env."""
    if override_url:
        return override_url

    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        return db_url

    # Optional fallback if individual DB_* variables are used instead of DATABASE_URL
    host = os.getenv("DB_HOST", "").strip()
    name = os.getenv("DB_NAME", "").strip()
    user = os.getenv("DB_USER", "").strip()
    password = os.getenv("DB_PASS", "").strip()
    port = os.getenv("DB_PORT", "5432").strip()
    sslmode = os.getenv("DB_SSLMODE", "require").strip()

    if host and name and user and password:
        return (
            f"postgresql://{user}:{password}@{host}:{port}/{name}"
            f"?sslmode={sslmode}"
        )

    raise DatabaseUnavailableError(
        "DATABASE_URL is not configured. Copy .env.example to .env and set your Supabase connection string."
    )


@contextmanager
def get_db(database_url=None):
    """
    Open a database connection + DictCursor, commit on success,
    roll back on errors, and always close both cursor and connection.
    """
    dsn = get_database_url(database_url)
    conn = None
    cur = None
    try:
        conn = psycopg2.connect(dsn, connect_timeout=10)
        cur = conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
        yield cur
        conn.commit()
    except psycopg2.OperationalError as exc:
        if conn is not None:
            conn.rollback()
        raise DatabaseUnavailableError(f"Could not connect to database: {exc}") from exc
    except Exception:
        if conn is not None:
            conn.rollback()
        raise
    finally:
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()
