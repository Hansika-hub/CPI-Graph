"""Build one reviewed base-2024 release from saved API rows and published weights."""
import argparse
import csv
import json
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from . import db, engine
from .importer import import_dir, _dec


def build(source, output):
    source, output = Path(source), Path(output)
    meta = json.loads((source / "release.json").read_text())
    rid = meta["release_id"].strip()
    published = date.fromisoformat(meta["published"])
    if not rid or not meta["source"].strip() or not meta["status"]:
        raise ValueError("Missing release metadata")
    scope = (meta["state"], meta["sector"], 2024)
    with (source / "divisions.csv").open(newline="", encoding="utf-8-sig") as f:
        divisions = list(csv.DictReader(f))
    codes = {d["code"] for d in divisions}
    if len(divisions) != 12 or len(codes) != 12 or "" in codes:
        raise ValueError("Expected 12 unique division codes")
    head, cfpi = meta["headline_code"], meta["cfpi_code"]
    if len(codes | {head, cfpi}) != 14 or not head or not cfpi:
        raise ValueError("Headline, CFPI and divisions need distinct codes")
    cats = [(head, "General", "", "headline", "headline;overall"),
            (cfpi, "Consumer Food Price Index", "", "aggregate", "cfpi;food inflation")]
    weights = []
    for d in divisions:
        code = d["code"]
        cats.append((code, d["name"], head, "division",
                     "food;food inflation" if d["name"].casefold() == "food and beverages" else ""))
        weights.append((*scope, code, d["weight"], rid, d["source_page"]))

    data = json.loads((source / "api.json").read_text(), parse_float=Decimal)["data"]
    seen, observations = set(), []
    for row in data:
        if (row["state"], row["sector"], int(row["base_year"])) != scope or row["series"] != "Current":
            continue
        if any(row.get(k) for k in ("group", "class", "sub_class", "item")):
            continue
        code = row["code"]
        if code not in codes | {head, cfpi}:
            continue
        month = datetime.strptime(f"{row['year']} {row['month']}", "%Y %B").strftime("%Y-%m")
        if month not in meta["status"]:
            continue
        if (code, month) in seen:
            raise ValueError(f"Duplicate {code}@{month}")
        seen.add((code, month))
        value = _dec(str(row["index"]), f"{code}@{month}")
        observations.append((*scope, code, month, str(value), rid, meta["status"][month]))
    for month in meta["status"]:
        missing = sorted(c for c in codes | {head} if (c, month) not in seen)
        if missing:
            raise ValueError(f"Missing {month}: {missing}")

    tables = {
        "categories": ("category_code,name,parent_code,kind,aliases", cats),
        "releases": ("release_id,published", [(rid, published)]),
        "weights": ("geography,sector,base_year,category_code,weight,release_id,source_page", weights),
        "observations": ("geography,sector,base_year,category_code,ref_month,index_value,release_id,status", observations),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        for name, (header, rows) in tables.items():
            with (stage / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(header.split(","))
                writer.writerows(rows)
        conn = db.connect()
        try:
            import_dir(conn, stage)
            report = engine.reconcile_all(conn, *scope)
            for result in report:
                month = result["month"]
                if not result["ok"]:
                    raise ValueError(f"Headline mismatch: {result}")
                if engine.prev_year(month) in meta["status"]:
                    breakdown = engine.contribution_breakdown(conn, *scope, month)
                    if not breakdown.reconciled:
                        raise ValueError(f"YoY mismatch: {month}")
                    result["residual_pp"] = breakdown.residual
                    result["contributions_pp"] = breakdown.contributions
        finally:
            conn.close()
        (stage / "audit.json").write_text(json.dumps(dict(release=meta, months=report), default=str, indent=2))
        stage.rename(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("output")
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output), default=str, indent=2))
