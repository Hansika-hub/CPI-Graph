"""Idempotent CSV importer. Re-running the same import changes nothing.

Expected files in the import directory:
  releases.csv      release_id,published
  categories.csv    category_code,name,parent_code,kind,aliases
  observations.csv  geography,sector,base_year,category_code,ref_month,index_value,release_id,status
  weights.csv       geography,sector,base_year,category_code,weight,release_id,source_page
"""
from __future__ import annotations

import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

WEIGHT_TOTAL = Decimal("100")
WEIGHT_TOL = Decimal("0.05")


class ImportValidationError(ValueError):
    pass


def _rows(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _dec(value: str, what: str) -> Decimal:
    try:
        d = Decimal(value.strip())
    except (InvalidOperation, AttributeError):
        raise ImportValidationError(f"{what}: not a number: {value!r}")
    if not d.is_finite() or d <= 0:
        raise ImportValidationError(f"{what}: must be positive: {value!r}")
    return d


def import_dir(conn, directory: str | Path) -> dict[str, int]:
    d = Path(directory)
    releases, cats = _rows(d / "releases.csv"), _rows(d / "categories.csv")
    obs, wts = _rows(d / "observations.csv"), _rows(d / "weights.csv")

    for r in obs:
        _dec(r["index_value"], f"index {r['category_code']} {r['ref_month']}")
        if r["status"] not in ("provisional", "final"):
            raise ImportValidationError(f"bad status {r['status']!r}")
    kinds = {c["category_code"]: c["kind"] for c in cats}
    sums: dict[tuple, Decimal] = defaultdict(Decimal)
    for w in wts:
        val = _dec(w["weight"], f"weight {w['category_code']}")
        if not w["source_page"].strip():
            raise ImportValidationError(f"weight {w['category_code']} has no source_page")
        if kinds.get(w["category_code"]) == "division":
            sums[(w["geography"], w["sector"], w["base_year"], w["release_id"])] += val
    for key, total in sums.items():
        if abs(total - WEIGHT_TOTAL) > WEIGHT_TOL:
            raise ImportValidationError(f"division weights for {key} sum to {total}, expected {WEIGHT_TOTAL}")

    with conn:  # single transaction: all or nothing
        conn.execute("PRAGMA defer_foreign_keys=ON")
        conn.executemany("INSERT OR REPLACE INTO release VALUES (?,?)",
                         [(r["release_id"], r["published"]) for r in releases])
        conn.executemany("INSERT OR REPLACE INTO category VALUES (?,?,?,?,?)",
                         [(c["category_code"], c["name"], c["parent_code"] or None, c["kind"], c.get("aliases", ""))
                          for c in cats])
        conn.executemany("INSERT OR REPLACE INTO observation VALUES (?,?,?,?,?,?,?,?)",
                         [(o["geography"], o["sector"], int(o["base_year"]), o["category_code"], o["ref_month"],
                           o["index_value"].strip(), o["release_id"], o["status"]) for o in obs])
        conn.executemany("INSERT OR REPLACE INTO weight VALUES (?,?,?,?,?,?,?)",
                         [(w["geography"], w["sector"], int(w["base_year"]), w["category_code"],
                           w["weight"].strip(), w["release_id"], w["source_page"]) for w in wts])
    return {"releases": len(releases), "categories": len(cats), "observations": len(obs), "weights": len(wts)}
