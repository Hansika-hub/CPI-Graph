"""Snapshot-bound semantic inputs for the live history dashboard."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from cpigraph.ontology_hierarchy import validate


def snapshot_digest(database):
    return sha256(database.read_bytes()).hexdigest()


def check_hierarchy(con, parents):
    codes = {code for code, in con.execute("SELECT code FROM category")}
    if validate(codes, parents.items()) != ["GENERAL"]:
        raise ValueError("The published hierarchy must connect every CPI category to headline CPI.")


def load(database):
    digest = snapshot_digest(database)
    initial = database.with_name("semantic-publication.json")
    result = json.loads(initial.read_text()) if initial.exists() else {}
    result = result.get("sections", {}) if result.get("snapshot") == digest else {}
    store = database.with_name("ontology-reviews.db")
    if store.exists():
        with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='semantic_publication'").fetchone():
                result.update((name, json.loads(payload)) for name, payload in db.execute(
                    "SELECT section, payload FROM semantic_publication WHERE snapshot=?", (digest,)
                ))
    return result


def publish(database, section, payload, *, digest=None):
    """Commit one reviewed section atomically without overwriting other sections."""
    snapshot = snapshot_digest(database)
    if digest is not None and snapshot != digest:
        raise ValueError("The snapshot changed. Review the new edition before publishing.")
    store = database.with_name("ontology-reviews.db")
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS semantic_publication (
            snapshot TEXT NOT NULL, section TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY (snapshot, section)
        )""")
        db.execute("INSERT OR REPLACE INTO semantic_publication VALUES (?, ?, ?)",
                   (snapshot, section, json.dumps(payload)))
