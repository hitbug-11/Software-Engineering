"""SQLite connection and transaction boundaries."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .profiles import extend_profiles


class Database:
    """Use one connection per operation, including concurrent operations."""

    def __init__(self, path: str | Path) -> None:
        """Configure a file database; no file is created by the constructor."""
        self.path = Path(path)

    def initialize(self) -> None:
        """Create the lab-five schema without replacing an existing file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("xb"):
            pass
        connection = self._connect()
        try:
            schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            connection.executescript(schema)
        finally:
            connection.close()
        self.upgrade()

    def upgrade(self) -> None:
        """Apply additive migrations before serving the first request."""
        self.ensure_appeals()
        with self.transaction() as tx:
            extend_profiles(tx)

    def ensure_appeals(self) -> None:
        """Upgrade 1.0 databases in place without replacing rows or tables."""
        connection = self._connect()
        try:
            migration = (
                Path(__file__).with_name("appeals.sql").read_text(encoding="utf-8")
            )
            connection.executescript("BEGIN IMMEDIATE;\n" + migration + "\nCOMMIT;")
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        """Commit one outer operation, or roll back every partial change."""
        connection = self._connect()
        try:
            # Acquire the writer slot BEFORE reading application/quota state.
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()
