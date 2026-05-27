"""Base connector — wraps sqlite3, CSV, and optional PostgreSQL/MySQL."""

import csv
import sqlite3
from pathlib import Path
from typing import Iterator, Any


class BaseConnector:
    def count(self, table: str) -> int:
        raise NotImplementedError

    def columns(self, table: str) -> list[dict]:
        """Return list of {name, type} dicts."""
        raise NotImplementedError

    def fetch_all(self, table: str, columns: list[str] | None = None) -> list[dict]:
        raise NotImplementedError

    def execute(self, sql: str) -> list[dict]:
        raise NotImplementedError

    def tables(self) -> list[str]:
        raise NotImplementedError

    def close(self):
        pass


class SQLiteConnector(BaseConnector):
    def __init__(self, path: str):
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row

    def tables(self) -> list[str]:
        cur = self._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return [r[0] for r in cur.fetchall()]

    def count(self, table: str) -> int:
        cur = self._conn.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]

    def columns(self, table: str) -> list[dict]:
        cur = self._conn.execute(f"PRAGMA table_info({table})")
        return [{"name": r["name"], "type": r["type"]} for r in cur.fetchall()]

    def fetch_all(self, table: str, columns: list[str] | None = None) -> list[dict]:
        cols = ", ".join(columns) if columns else "*"
        cur = self._conn.execute(f"SELECT {cols} FROM {table}")
        return [dict(r) for r in cur.fetchall()]

    def execute(self, sql: str) -> list[dict]:
        cur = self._conn.execute(sql)
        return [dict(r) for r in cur.fetchall()]

    def close(self):
        self._conn.close()


class CSVConnector(BaseConnector):
    def __init__(self, directory: str):
        self._dir = Path(directory)

    def _path(self, table: str) -> Path:
        return self._dir / f"{table}.csv"

    def tables(self) -> list[str]:
        return [f.stem for f in self._dir.glob("*.csv")]

    def count(self, table: str) -> int:
        with open(self._path(table)) as f:
            return sum(1 for _ in f) - 1  # minus header

    def columns(self, table: str) -> list[dict]:
        with open(self._path(table)) as f:
            reader = csv.DictReader(f)
            return [{"name": col, "type": "TEXT"} for col in reader.fieldnames or []]

    def fetch_all(self, table: str, columns: list[str] | None = None) -> list[dict]:
        with open(self._path(table)) as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        if columns:
            rows = [{c: r[c] for c in columns if c in r} for r in rows]
        return rows

    def execute(self, sql: str) -> list[dict]:
        raise NotImplementedError("CSV connector doesn't support raw SQL")


def connect(dsn: str) -> BaseConnector:
    """
    Connect using a DSN string:
      sqlite:///path/to/db.sqlite
      csv:///path/to/directory
      postgresql://user:pass@host/db   (requires psycopg2)
      mysql://user:pass@host/db        (requires pymysql)
    """
    if dsn.startswith("sqlite:///"):
        return SQLiteConnector(dsn[len("sqlite:///"):])

    if dsn.startswith("csv:///"):
        return CSVConnector(dsn[len("csv:///"):])

    if dsn.startswith("postgresql://") or dsn.startswith("postgres://"):
        try:
            import psycopg2
            import psycopg2.extras
        except ImportError:
            raise ImportError("pip install migra-check[postgres] to use PostgreSQL")
        from migra.connectors.pg import PostgreSQLConnector
        return PostgreSQLConnector(dsn)

    if dsn.startswith("mysql://"):
        try:
            import pymysql
        except ImportError:
            raise ImportError("pip install migra-check[mysql] to use MySQL")
        from migra.connectors.mysql import MySQLConnector
        return MySQLConnector(dsn)

    raise ValueError(f"Unsupported DSN: {dsn}. Supported: sqlite:///, csv:///, postgresql://, mysql://")
