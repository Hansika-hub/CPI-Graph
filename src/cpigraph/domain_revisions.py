"""Review CPI definitions across reference months with versioned evidence."""
from calendar import month_name
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from zipfile import ZipFile

from .cpi_domain import food_measures, release_edition
from .domain_sources import decimal
from .ontology_review import fingerprint

DEFINITION_FIELDS = ("id", "label", "geography", "sector", "base_year", "units")


def measure_versions(catalogs, archive):
    """Build observed measure editions and fill missing prior PDFs from archived evidence."""
    editions = {}
    for catalog in catalogs:
        edition = release_edition(catalog)
        if not edition:
            raise ValueError(f"Unknown release heading in {catalog['source']['file']}.")
        base, month = edition
        if month in editions:
            raise ValueError(f"More than one release document covers {month}. Select one edition to review.")
        editions[month] = (base, catalog)

    versions = {}
    for month, (base, catalog) in sorted(editions.items()):
        current = versions[month] = {}
        division_rule = next(rule for rule in catalog["rules"] if rule["id"] == "division_contribution")
        for code, measure in food_measures(catalog).items():
            record = measure.model_dump(mode="json")
            definition = {key: record[key] for key in DEFINITION_FIELDS}
            definition.update(frequency="monthly", inflation_comparison="same month of previous year",
                              contribution_rule=division_rule if code == "01" else None)
            current[code] = dict(definition=definition, month=month, published_yoy=record["published_yoy"],
                                 evidence=record["evidence"])

        counts = Counter(row["code"] for row in catalog["division_annex"])
        for row in catalog["division_annex"]:
            code = row["code"]
            if counts[code] != 1 or code in current:
                continue
            definition = dict(id=code, label=row["label"], geography="All India", sector="Combined",
                              base_year=base, units={"yoy": "percent", "contribution": "percentage points"},
                              frequency="monthly", inflation_comparison="same month of previous year",
                              contribution_rule=division_rule)
            current[code] = dict(definition=definition, month=month, published_yoy=row["yoy"],
                                 evidence={**catalog["source"], "page": row["page"], "excerpt": row["excerpt"]})

    with ZipFile(archive) as bundle:
        members = set(bundle.namelist())
        for month, (base, catalog) in sorted(editions.items()):
            prior_month = previous_month(month)
            if prior_month in editions:
                continue
            current = versions[month]
            prior = versions.setdefault(prior_month, {})
            cfpi = current.get("CFPI")
            summary = {(row["code"], row["month"]): row for row in catalog.get("national_summary", [])}
            previous_cfpi = summary.get(("CFPI", prior_month))
            current_cfpi = summary.get(("CFPI", month))
            if (cfpi and previous_cfpi and current_cfpi
                    and decimal(current_cfpi["yoy"]) == decimal(cfpi["published_yoy"])):
                prior["CFPI"] = {
                    **cfpi, "month": prior_month, "published_yoy": previous_cfpi["yoy"],
                    "evidence": {**catalog["source"], "page": previous_cfpi["page"],
                                 "excerpt": previous_cfpi["excerpt"]},
                }

            member = f"Current-{prior_month}-1.json"
            if member not in members:
                continue
            raw = bundle.read(member)
            fingerprint_ = sha256(raw).hexdigest()
            year, number = prior_month.split("-")
            rows = defaultdict(list)
            for offset, row in enumerate(json.loads(raw)["data"]):
                scope = ("All India", "Combined", "Current", year, month_name[int(number)], str(base))
                if tuple(str(row.get(key)) for key in ("state", "sector", "series", "year", "month", "base_year")) != scope:
                    continue
                if not any(row.get(level) for level in ("group", "class", "sub_class", "item")):
                    rows[row.get("code")].append((offset, row))
            for code, record in current.items():
                if len(rows[code]) != 1 or code in prior or record["definition"]["contribution_rule"] is None:
                    continue
                offset, row = rows[code][0]
                rate = decimal(row.get("inflation"))
                if rate is None or not isinstance(row.get("division"), str):
                    continue
                definition = {**record["definition"], "label": " ".join(row["division"].split())}
                prior[code] = dict(definition=definition, month=prior_month, published_yoy=str(rate),
                                   evidence={"file": member, "sha256": fingerprint_,
                                             "locator": f"$.data[{offset}]", "excerpt": json.dumps(row, ensure_ascii=False)})
    return dict(sorted((month, rows) for month, rows in versions.items() if rows))


def previous_month(month):
    year, number = map(int, month.split("-"))
    return f"{year - 1}-12" if number == 1 else f"{year}-{number - 1:02d}"


def compare_measure(versions, code, month, review_events):
    """Carry an approval only through a continuous run of unchanged definitions."""
    current = versions[month][code]
    previous = versions.get(previous_month(month), {}).get(code)
    changes, status, review = compare_editions(previous, current, review_events)
    if status != "needs_review" or not previous or changes:
        return previous, changes, status, review
    prior_status = compare_measure(versions, code, previous["month"], review_events)
    if prior_status[2] in {"approved", "carried_forward"}:
        return previous, changes, "carried_forward", prior_status[3]
    return previous, changes, status, review


def events(store):
    if not store.exists():
        return []
    with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'semantic_review'").fetchone():
            return []
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM semantic_review ORDER BY id")]


def save_decision(store, record, decision, reviewer, reason):
    if decision not in {"approved", "rejected"} or not reviewer.strip() or not reason.strip():
        raise ValueError("Enter a reviewer name and a reason.")
    with closing(sqlite3.connect(store)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS semantic_review (
            id INTEGER PRIMARY KEY, record TEXT NOT NULL, decision TEXT NOT NULL, reviewer TEXT NOT NULL,
            reason TEXT NOT NULL, reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("INSERT INTO semantic_review(record, decision, reviewer, reason) VALUES (?, ?, ?, ?)",
                   (definition_key(record), decision, reviewer.strip(), reason.strip()))


def definition_key(record):
    return fingerprint({"month": record["month"], "definition": record["definition"]})


def compare_editions(previous, current, review_events):
    """Only an approval on the previous observed edition can carry forward."""
    latest = {row["record"]: row for row in review_events}
    changes = {}
    if previous:
        old, new = previous["definition"], current["definition"]
        changes = {key: {"previous": old.get(key), "current": new.get(key)}
                   for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key)}
    def decision(record):
        matches = [latest[key] for key in (definition_key(record), fingerprint(record)) if key in latest]
        return max(matches, key=lambda row: row["id"], default=None)

    direct = decision(current)
    prior = decision(previous) if previous else None
    if direct:
        return changes, direct["decision"], direct
    if previous and not changes and prior and prior["decision"] == "approved":
        return changes, "carried_forward", prior
    return changes, "needs_review", None
