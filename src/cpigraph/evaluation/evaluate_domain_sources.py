"""Run the WPI transfer pilot or the optional live CPI source comparison."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from time import perf_counter
from zipfile import ZipFile

from openpyxl import load_workbook

from cpigraph.cpi_domain import extract_release, food_measures
from cpigraph.domain_sources import audit_division_sources, compare_model, decimal
from cpigraph.gemini import GeminiClient, GeminiError
from cpigraph.release_reconciliation import read_release_extract

ROOT = Path(__file__).resolve().parents[3]
WPI_RELEASE = "https://eaindustry.nic.in/press_release/press_release_202610.pdf"
MONTHS = ("2026-09", "2026-10")
# Annexure I values for series outside the six WPI rows loaded by build_history.
# The release gives level and label, while the workbook supplies commodity codes.
REFERENCE = (
    ("ALL", "All Commodities", "100.00000", "112.5", "113.3"),
    ("Major Group", "Primary Articles", "22.75730", "120.3", "120.6"),
    ("Major Group", "Manufactured Products", "63.12837", "110.2", "110.2"),
    ("Group", "Coal and Lignite", "0.74136", "95.1", "96.9"),
    ("Group", "Mineral Oils", "8.19208", "119.3", "124.9"),
    ("Group", "Electricity", "4.46349", "92.0", "96.5"),
)


def normalize(label):
    label = re.sub(r"^(?:[IVX]+\.?|\([A-Z]\)\.?)\s+", "", label, flags=re.I)
    return " ".join(label.casefold().replace("&", " and ").split())


def match_candidate(candidates, level, label):
    found = candidates[(level, normalize(label))]
    return found[0] if len(found) == 1 else None


def wpi_pilot(archive):
    started = perf_counter()
    with ZipFile(archive) as bundle:
        raw = bundle.read("wpi.xlsx")
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    candidates = defaultdict(list)
    try:
        sheet = workbook.active
        rows = iter(sheet.values)
        header = next(rows)
        if header[:4] != ("Level", "Commodity Name", "Commodity Code", "Commodity Weight"):
            raise ValueError("Unexpected WPI workbook headers.")
        columns = {}
        for index, label in enumerate(header[4:], 4):
            month = datetime.strptime(label, "%b-%y").strftime("%Y-%m")
            if month in columns:
                raise ValueError("Duplicate WPI month.")
            columns[month] = index
        for row_number, row in enumerate(rows, 2):
            level, name, code, weight = row[:4]
            if level not in {"ALL", "Major Group", "Group"} or not isinstance(name, str) or not code:
                continue
            candidates[(level, normalize(name))].append({
                "code": str(code), "locator": f"{sheet.title}!{row_number}",
                "values": [decimal(weight), *(decimal(row[columns[month]]) for month in MONTHS)],
            })
    finally:
        workbook.close()
    results = []
    for level, label, *expected in REFERENCE:
        found = match_candidate(candidates, level, label)
        checks = dict(zip(("weight", *MONTHS),
                          [value == decimal(ref) for value, ref in zip(found["values"], expected)]
                          if found else [False] * len(expected)))
        results.append({"level": level, "label": label, "code": found["code"] if found else None,
                        "locator": found["locator"] if found else None, "checks": checks,
                        "status": "matched" if all(checks.values()) else "needs_review"})
    chosen = ("Group", "electricity")
    single_electricity = len(candidates[chosen]) == 1
    if single_electricity:
        candidates[chosen].append(dict(candidates[chosen][0], code="ambiguous"))
    controls = {
        "ambiguous_label": single_electricity and match_candidate(candidates, "Group", "Electricity") is None,
        "wrong_level": match_candidate(candidates, "Major Group", "Electricity") is None,
        "absent_label": match_candidate(candidates, "Group", "Consumer Food Price Index") is None,
    }
    return {
        "scope": "All India WPI, base 2022–23, six held-out series",
        "reference": {"url": WPI_RELEASE, "locator": "WPI Annexure I, September and October 2026"},
        "workbook_sha256": sha256(raw).hexdigest(),
        "matched_series": sum(row["status"] == "matched" for row in results),
        "matched_values": sum(sum(row["checks"].values()) for row in results),
        "total_series": len(results), "total_values": 3 * len(results),
        "controls_abstained": controls, "unsafe_matches_in_controls": sum(not status for status in controls.values()),
        "rows_needing_review": sum(row["status"] == "needs_review" for row in results),
        "runtime_seconds": round(perf_counter() - started, 3), "human_review_minutes": None,
        "results": results,
    }


def gemini_comparison(model=None):
    if model is None:
        try:
            model = GeminiClient()
        except GeminiError as error:
            return {"status": "unavailable", "reason": str(error)}
    data = ROOT / "data" / "real"
    october = extract_release(data / "october-release.pdf")
    september_pdf = data / "2026-09-release.pdf"
    september = (extract_release(september_pdf) if september_pdf.is_file()
                 else read_release_extract(data / "2026-09-release-extract.json"))
    cases = (
        ("2026-09", september, {"division_09_yoy", "division_01_weight"}),
        ("2026-10", october, {"division_01_index", "cfpi_api_coverage"}),
    )
    results = []
    for month, release, selected in cases:
        claims = audit_division_sources(release, food_measures(release),
                                        ROOT / "history" / "sources.zip", data / "Annex_5.3.xlsx")
        for claim in claims:
            if claim["id"] in selected:
                result = compare_model([claim], model)
                results.append({"month": month, "id": claim["id"], **result, "usage": model.usage})
    return {"model": model.model, "results": results, "status_counts": dict(Counter(row["status"] for row in results))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gemini", action="store_true", help="Run the live Gemini selection on four published claims.")
    arguments = parser.parse_args()
    report = gemini_comparison() if arguments.gemini else wpi_pilot(ROOT / "history" / "sources.zip")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if arguments.gemini and (
        report.get("status") == "unavailable" or report["status_counts"].get("unavailable")
    ):
        raise SystemExit(1)
    if not arguments.gemini and (
        report["matched_values"] != report["total_values"] or report["unsafe_matches_in_controls"]
    ):
        raise SystemExit(1)
