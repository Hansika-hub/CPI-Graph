"""Persist structural reviews and expose only certified CPI paths."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3

from .ontology_hierarchy import validate


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def proposals(artifact):
    for hierarchy in artifact["hierarchies"]:
        for edge in hierarchy["edges"]:
            yield {"kind": "Hierarchy", "table": hierarchy["table"], **edge}
    for join in artifact["join_candidates"]:
        yield {"kind": "Join", **join}
    for label in artifact["semantic_ontology"]["proposals"]:
        yield {"kind": "Label", **label}


def save_proposal(store, artifact):
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS proposal (
            id INTEGER PRIMARY KEY, scope TEXT UNIQUE NOT NULL,
            snapshot TEXT NOT NULL, payload TEXT NOT NULL
        )""")
        db.execute("INSERT OR REPLACE INTO proposal(scope, snapshot, payload) VALUES (?, ?, ?)",
                   (fingerprint(artifact), artifact["provenance"]["snapshot_sha256"], json.dumps(artifact)))


def load_proposal(store, snapshot):
    if not store.exists():
        return None
    with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("SELECT payload FROM proposal WHERE snapshot = ? ORDER BY id DESC LIMIT 1",
                         (snapshot,)).fetchone()
    return json.loads(row[0]) if row else None


def review_log(store, artifact):
    if not store.exists():
        return []
    scope = fingerprint(artifact)
    with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review'").fetchone():
            return []
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            """SELECT proposal, decision, reviewer, reason, reviewed_at
               FROM review WHERE scope = ? ORDER BY id""", (scope,)
        )]


def latest(events):
    return {event["proposal"]: dict(event) for event in events}


def certified_parents(items, decisions, codes):
    edges = [(item["child"], item["parent"]) for key, item in items.items()
             if item["kind"] == "Hierarchy" and item["table"] == "category"
             and decisions.get(key, {}).get("decision") == "certified"]
    validate(set(codes), edges)
    if any(child == "GENERAL" for child, _ in edges):
        raise ValueError("The CPI headline must remain the root.")
    return dict(edges)


def save_review(store, artifact, selected, decision, reviewer, reason, codes):
    reviewer, reason = reviewer.strip(), reason.strip()
    items = {fingerprint(item): item for item in proposals(artifact)}
    if (not reviewer or not reason or not selected or not set(selected) <= items.keys()
            or decision not in {"certified", "rejected"}):
        raise ValueError("Select proposals and enter a reviewer name and reason.")

    scope = fingerprint(artifact)
    with closing(sqlite3.connect(store)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS review (
            id INTEGER PRIMARY KEY, scope TEXT NOT NULL, proposal TEXT NOT NULL,
            decision TEXT NOT NULL, reviewer TEXT NOT NULL, reason TEXT NOT NULL,
            reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS review_scope ON review(scope, id)")
        decisions = latest(db.execute(
            "SELECT proposal, decision FROM review WHERE scope = ? ORDER BY id", (scope,)
        ))
        decisions.update({key: {"decision": decision} for key in selected})
        certified_parents(items, decisions, codes)
        certified_sources = [tuple(item["source"]) for key, item in items.items()
                             if item["kind"] == "Join" and key in decisions
                             and decisions[key]["decision"] == "certified"]
        if len(set(certified_sources)) != len(certified_sources):
            raise ValueError("Reject the previously certified join before certifying another target for the same column.")
        db.executemany("INSERT INTO review(scope, proposal, decision, reviewer, reason) VALUES (?, ?, ?, ?, ?)",
                       [(scope, key, decision, reviewer, reason) for key in dict.fromkeys(selected)])


def cpi_path(code, parents):
    chain = [code]
    while chain[-1] != "GENERAL":
        parent = parents.get(chain[-1])
        if parent is None:
            raise ValueError(f"No certified path to headline CPI. Review the parent of {chain[-1]}.")
        if parent in chain:
            raise ValueError("The CPI hierarchy contains a cycle.")
        chain.append(parent)
    return chain
