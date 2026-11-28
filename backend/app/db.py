from contextlib import contextmanager
from typing import Iterator
import psycopg
from psycopg.rows import dict_row
from app.config import settings


@contextmanager
def get_db_connection() -> Iterator[psycopg.Connection]:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured in .env")
    conn = psycopg.connect(settings.database_url, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()