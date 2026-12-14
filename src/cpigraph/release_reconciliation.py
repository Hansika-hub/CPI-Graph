"""Reconcile release vintages and archived API data at a single explicit CPI scope."""
from calendar import month_name
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
import json
from zipfile import ZipFile

from .cpi_domain import release_catalog, release_edition
from .domain_sources import decimal
from .engine import yoy_pct

SCOPE = {"geography": "All India", "sector": "Combined", "base_year": 2024}


def read_release_extract(path):
    raw = path.read_bytes()
    source = json.loads(raw)
    return release_catalog(source["pages"], dict(
        file=path.name, url=source["source_url"], sha256=sha256(raw).hexdigest(), kind="transcribed_extract",
    ))


def published_observations(catalogs):
    observations = defaultdict(list)
    for catalog in catalogs:
        edition = release_edition(catalog)
        if not edition or edition[0] != SCOPE["base_year"]:
            continue
        _, month = edition
        divisions = [dict(row, month=month, vintage="provisional") for row in catalog["division_annex"]]
        for row in [*catalog["national_summary"], *divisions]:
            evidence = {**catalog["source"], "locator": f"page {row['page']}", "excerpt": row["excerpt"]}
            observations[row["month"], row["code"]].append(dict(
                index=row["index"], yoy=row["yoy"], vintage=row["vintage"], release_month=month, evidence=evidence,
            ))
    return observations


def archived_observations(bundle, month):
    year, number = month.split("-")
    member = f"Current-{month}-1.json"
    if member not in bundle.namelist():
        return {}
    raw = bundle.read(member)
    digest = sha256(raw).hexdigest()
    url_member = member.removesuffix(".json") + ".url"
    url = bundle.read(url_member).decode().strip() if url_member in bundle.namelist() else None
    observations = defaultdict(list)
    for offset, row in enumerate(json.loads(raw)["data"]):
        scope = (row["state"], row["sector"], str(row["base_year"]), row["series"], row["year"], row["month"])
        wanted = (SCOPE["geography"], SCOPE["sector"], str(SCOPE["base_year"]),
                  "Current", year, month_name[int(number)])
        if scope != wanted or any(row.get(level) for level in ("group", "class", "sub_class", "item")):
            continue
        code = row["code"] or ("GENERAL" if row.get("division") == "CPI (General)" else None)
        if not code:
            continue
        observations[code].append(dict(
            index=row["index"], yoy=row["inflation"], vintage="unspecified",
            evidence={"file": member, "url": url, "sha256": digest, "locator": f"$.data[{offset}]", "kind": "api"},
        ))
    return observations


def compare_observations(publication, api):
    comparisons = {}
    for field in ("index", "yoy"):
        left, right = decimal(publication[field]), decimal(api[field]) if api else None
        status = "missing" if left is None or right is None else "match" if left == right else "disagreement"
        comparisons[field] = {"status": status, "difference": str(left - right) if status != "missing" else None}
    return comparisons


def reconcile_releases(catalogs, archive):
    published = published_observations(catalogs)
    months = {month for month, _ in published}
    prior_year = {month: f"{int(month[:4]) - 1:04}{month[4:]}" for month in months}
    with ZipFile(archive) as bundle:
        archived = {month: archived_observations(bundle, month) for month in sorted(months | set(prior_year.values()))}

    reconciled = {}
    for (month, code), publications in sorted(published.items()):
        api_candidates = archived[month].get(code, [])
        api = api_candidates[0] if len(api_candidates) == 1 else None
        previous_candidates = archived[prior_year[month]].get(code, [])
        previous = previous_candidates[0] if len(previous_candidates) == 1 else None
        current_index = decimal(api["index"]) if api else None
        previous_index = decimal(previous["index"]) if previous else None
        calculated = None
        if current_index is not None and current_index > 0 and previous_index is not None and previous_index > 0:
            calculated = {"value": str(yoy_pct(current_index, previous_index).quantize(Decimal(".01"), ROUND_HALF_UP)),
                          "current_month": month, "prior_month": prior_year[month],
                          "current_index": api["index"], "prior_index": previous["index"],
                          "inputs": [api["evidence"], previous["evidence"]]}
        editions = [dict(row, api_comparison=compare_observations(row, api)) for row in publications]
        editions.sort(key=lambda row: (row["vintage"] != "final", row["release_month"]))
        duplicate_vintage = any(count > 1 for count in Counter(row["vintage"] for row in editions).values())
        disagreement = any(check["status"] == "disagreement" for row in editions for check in row["api_comparison"].values())
        revision = len({(decimal(row["index"]), decimal(row["yoy"])) for row in editions}) > 1
        reconciled.setdefault(month, {})[code] = {
            "scope": SCOPE, "published": editions, "api": api_candidates, "calculated_yoy": calculated,
            "previous_api": previous_candidates,
            "review_status": "needs_review" if len(api_candidates) > 1 or duplicate_vintage or disagreement
            else "published_revision" if revision else "comparison_available" if api else "release_only",
        }
    return reconciled
