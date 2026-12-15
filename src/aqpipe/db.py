"""A thin database layer over SQLite and PostgreSQL.

SQL is written once with ``?`` placeholders and portable syntax
(``INSERT ... ON CONFLICT ... DO UPDATE`` and window functions work on both).
The PostgreSQL driver uses ``%s``, so placeholders are converted on the fly.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from importlib import resources
from pathlib import Path
from typing import Any


class Database:
    def __init__(self, url: str) -> None:
        self.url = url
        if url.startswith("sqlite:///"):
            path = Path(url.removeprefix("sqlite:///"))
            path.parent.mkdir(parents=True, exist_ok=True)
            self.dialect = "sqlite"
            self._conn: Any = sqlite3.connect(path)
        elif url.startswith(("postgresql://", "postgres://")):
            import psycopg  # optional dependency: pip install aqpipe[postgres]

            self.dialect = "postgresql"
            self._conn = psycopg.connect(url)
        else:
            raise ValueError(f"unsupported database URL: {url!r}")

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.dialect == "postgresql" else sql

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        cursor = self._conn.cursor()
        cursor.execute(self._sql(sql), params)
        self._conn.commit()

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> None:
        cursor = self._conn.cursor()
        cursor.executemany(self._sql(sql), list(rows))
        self._conn.commit()

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
        cursor = self._conn.cursor()
        cursor.execute(self._sql(sql), params)
        return [tuple(row) for row in cursor.fetchall()]

    def run_script(self, name: str) -> None:
        """Run a packaged .sql file, statement by statement, in one transaction."""
        text = resources.files("aqpipe.sql").joinpath(name).read_text(encoding="utf-8")
        statements = [s.strip() for s in text.split(";") if s.strip() and not _comment_only(s)]
        cursor = self._conn.cursor()
        try:
            for statement in statements:
                cursor.execute(statement)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def close(self) -> None:
        self._conn.close()


def _comment_only(statement: str) -> bool:
    return all(line.strip().startswith("--") or not line.strip() for line in statement.splitlines())
