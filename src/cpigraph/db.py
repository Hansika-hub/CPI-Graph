"""SQLite storage. Index values and weights are stored as TEXT to keep exact decimals."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

SCHEMA = """
CREATE TABLE IF NOT EXISTS release(
  release_id TEXT PRIMARY KEY,
  published  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS category(
  category_code TEXT PRIMARY KEY,
  name          TEXT NOT NULL,
  parent_code   TEXT REFERENCES category(category_code),
  kind          TEXT NOT NULL CHECK(kind IN ('headline','division','aggregate')),
  aliases       TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS observation(
  geography TEXT NOT NULL, sector TEXT NOT NULL, base_year INTEGER NOT NULL,
  category_code TEXT NOT NULL REFERENCES category(category_code),
  ref_month TEXT NOT NULL, index_value TEXT NOT NULL,
  release_id TEXT NOT NULL REFERENCES release(release_id),
  status TEXT NOT NULL CHECK(status IN ('provisional','final')),
  PRIMARY KEY(geography, sector, base_year, category_code, ref_month, release_id)
);
CREATE TABLE IF NOT EXISTS weight(
  geography TEXT NOT NULL, sector TEXT NOT NULL, base_year INTEGER NOT NULL,
  category_code TEXT NOT NULL REFERENCES category(category_code),
  weight TEXT NOT NULL,
  release_id TEXT NOT NULL REFERENCES release(release_id),
  source_page TEXT NOT NULL,
  PRIMARY KEY(geography, sector, base_year, category_code, release_id)
);
"""


@dataclass(frozen=True)
class Obs:
    category_code: str
    ref_month: str
    index: Decimal
    status: str
    release_id: str
    published: str


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def get_obs(conn, geography, sector, base_year, code, month) -> Obs | None:
    """Latest-vintage observation for a series and month, or None."""
    row = conn.execute(
        """SELECT o.index_value, o.status, o.release_id, r.published
           FROM observation o JOIN release r ON r.release_id = o.release_id
           WHERE o.geography=? AND o.sector=? AND o.base_year=? AND o.category_code=?
             AND o.ref_month=? ORDER BY r.published DESC LIMIT 1""",
        (geography, sector, base_year, code, month),
    ).fetchone()
    if row is None:
        return None
    return Obs(code, month, Decimal(row["index_value"]), row["status"], row["release_id"], row["published"])


def get_weights(conn, geography, sector, base_year) -> dict[str, tuple[Decimal, str, str]]:
    """Latest weight per category: code -> (weight, release_id, source_page)."""
    rows = conn.execute(
        """SELECT w.category_code, w.weight, w.release_id, w.source_page
           FROM weight w JOIN release r ON r.release_id = w.release_id
           WHERE w.geography=? AND w.sector=? AND w.base_year=?
           ORDER BY r.published ASC""",
        (geography, sector, base_year),
    ).fetchall()
    out = {}
    for r in rows:  # later releases overwrite earlier ones
        out[r["category_code"]] = (Decimal(r["weight"]), r["release_id"], r["source_page"])
    return out


def categories(conn) -> dict[str, sqlite3.Row]:
    return {r["category_code"]: r for r in conn.execute("SELECT * FROM category")}


def headline_code(conn) -> str:
    row = conn.execute("SELECT category_code FROM category WHERE kind='headline'").fetchone()
    if row is None:
        raise ValueError("no headline category defined")
    return row["category_code"]


def division_codes(conn) -> list[str]:
    return [r["category_code"] for r in conn.execute(
        "SELECT category_code FROM category WHERE kind='division' ORDER BY category_code")]
