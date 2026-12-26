from pathlib import Path

import psycopg

from . import config

SCHEMA = Path(__file__).parent / "sql" / "schema.sql"


def connect(url: str | None = None, **kwargs) -> psycopg.Connection:
    return psycopg.connect(url or config.DATABASE_URL, **kwargs)


def apply_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA.read_text())
    conn.commit()
