"""PostgreSQL connector (requires psycopg2)."""

import psycopg2
import psycopg2.extras
from migra.connectors.base import BaseConnector


class PostgreSQLConnector(BaseConnector):
    def __init__(self, dsn: str):
        self._conn = psycopg2.connect(dsn)
        self._conn.autocommit = True

    def _cursor(self):
        return self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def tables(self) -> list[str]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            """)
            return [r["table_name"] for r in cur.fetchall()]

    def count(self, table: str) -> int:
        with self._cursor() as cur:
            cur.execute(f"SELECT COUNT(*) as n FROM {table}")
            return cur.fetchone()["n"]

    def columns(self, table: str) -> list[dict]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT column_name as name, data_type as type, is_nullable
                FROM information_schema.columns
                WHERE table_name = %s AND table_schema = 'public'
                ORDER BY ordinal_position
            """, (table,))
            return [dict(r) for r in cur.fetchall()]

    def fetch_all(self, table: str, columns: list[str] | None = None) -> list[dict]:
        cols = ", ".join(columns) if columns else "*"
        with self._cursor() as cur:
            cur.execute(f"SELECT {cols} FROM {table}")
            return [dict(r) for r in cur.fetchall()]

    def execute(self, sql: str) -> list[dict]:
        with self._cursor() as cur:
            cur.execute(sql)
            return [dict(r) for r in cur.fetchall()]

    def close(self):
        self._conn.close()
