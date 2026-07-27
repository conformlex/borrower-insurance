"""SQLite connection helpers.

Foreign keys are off by default in SQLite, and a schema whose integrity
rests on foreign keys and triggers is worth nothing without them.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "insurance.db"
SQL_DIR = Path(__file__).resolve().parent.parent / "sql"


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def rebuild(path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Drop the database and recreate it from the SQL sources."""
    path = Path(path)
    if path.exists():
        path.unlink()
    conn = connect(path)
    for script in ("schema.sql", "reference_data.sql"):
        conn.executescript((SQL_DIR / script).read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()
    return conn


def legal(conn, code: str) -> float:
    """One legal parameter, by code.

    Read rather than hardcoded, everywhere. A threshold that lives in the
    database and in the generator is a threshold that will differ between
    them the first time a law changes.
    """
    row = conn.execute("SELECT value FROM legal_parameter WHERE code = ?",
                       (code,)).fetchone()
    if row is None:
        raise KeyError(f"unknown legal parameter {code}")
    return float(row["value"])
