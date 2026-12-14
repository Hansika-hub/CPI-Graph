from pathlib import Path
import sqlite3

from cpigraph.cpi_domain import extract_release, food_measures, release_catalog
from cpigraph.domain_revisions import compare_measure, events, measure_versions, save_decision
from cpigraph.domain_sources import audit_division_sources
from cpigraph.economic_evidence import methodology_reference, oil_hypotheses
from cpigraph.history_paths import trace

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "real"
ARCHIVE = ROOT / "history" / "sources.zip"


def test_september_annex_without_weights(tmp_path):
    # Normalized layout excerpt with publicly reported data from MoSPI's
    # September release, pp. 1, 2 and 6. This is a text fixture.
    pages = [
        "PRESS RELEASE OF CONSUMER PRICE INDEX ON BASE 2024=100 FOR SEPTEMBER, 2026",
        "Year-on-year inflation rate based on All India Consumer Food Price Index (CFPI) "
        "for the month of September, 2026 over September, 2025 is 7.74% (Provisional).",
        "", "", "",
        "Annexure- I All India General (Rural, Urban and Combined) division wise indices and inflation "
        "for September, 2026 (Provisional) Division code Division name Index Inflation "
        "Rural Urban Comb. Rural Urban Comb. "
        "01 Food and beverages 111.86 111.61 111.77 7.71 6.75 7.36 "
        "02 Paan, tobacco and intoxicants 108.56 109.06 108.72 4.55 5.37 4.80 "
        "03 Clothing and footwear 110.77 107.77 109.63 4.55 2.90 3.93 "
        "04 Housing, water, electricity, gas and other fuels 105.27 103.90 104.41 3.44 2.33 2.74 "
        "05 Furnishings, household equipment and routine household maintenance "
        "106.63 105.50 106.15 3.54 2.53 3.11 "
        "06 Health 104.99 105.78 105.30 1.41 1.39 1.40 "
        "07 Transport 106.28 105.92 106.12 5.09 4.90 5.01 "
        "08 Information and communication 106.39 105.65 106.06 2.56 2.29 2.44 "
        "09 Recreation, sport and culture 105.83 105.19 105.51 2.37 1.96 2.16 "
        "10 Education services 107.69 109.95 109.05 2.99 4.55 3.94 "
        "11 Restaurants and accommodation services 114.24 115.27 114.79 9.36 9.35 9.36 "
        "13 Personal care, social protection and miscellaneous goods and services "
        "126.06 124.41 125.35 14.52 12.75 13.75 "
        "All India 110.11 108.71 109.49 6.08 4.88 5.54 Note: Comb.: Combined",
    ]
    september = release_catalog(pages, {"file": "september-text-fixture", "sha256": "fixture"})
    october = extract_release(DATA / "october-release.pdf")
    measures = food_measures(september)
    assert {code: str(row.published_yoy) for code, row in measures.items()} == {"CFPI": "7.74", "01": "7.36"}
    assert len(september["division_annex"]) == 12
    assert all(row["weight"] is None for row in september["division_annex"])
    audit = audit_division_sources(september, measures, ARCHIVE, DATA / "Annex_5.3.xlsx")
    assert sum(row["status"] == "matched" for row in audit) == 20
    assert {row["id"] for row in audit if row["reason"].startswith("Sources disagree")} == {
        "division_05_index", "division_09_index", "division_09_yoy", "division_10_index",
    }
    assert all(row["status"] == "needs_review" for row in audit if row["id"].endswith("_weight"))

    versions = measure_versions([october, september], ARCHIVE)
    assert len(versions["2026-09"]) == 13
    assert {row["evidence"]["file"] for row in versions["2026-09"].values()} == {"september-text-fixture"}
    store = tmp_path / "reviews.sqlite"
    for code, record in versions["2026-09"].items():
        save_decision(store, record, "approved", "Test reviewer", "Verified definition")
        assert compare_measure(versions, code, "2026-10", events(store))[2] == "carried_forward"

    wrong_month = pages[:5] + [pages[5].replace("for September, 2026", "for August, 2026")]
    incomplete = release_catalog(wrong_month, september["source"])
    assert set(measure_versions([october, incomplete], ARCHIVE)["2026-09"]) == {"CFPI"}


def test_oil_hypotheses_retain_association_and_missing_evidence():
    with sqlite3.connect(ROOT / "history" / "history.sqlite") as connection:
        _, diagnostics = trace(connection, "2026-10")
    proposals = oil_hypotheses(diagnostics)
    assert [entry["association"]["n_obs"] for entry in proposals] == [42, 21, 21]
    assert [entry["association"]["grade"] for entry in proposals] == ["B", "C", "C"]
    assert all(entry["causal_status"] == "not_identified" and entry["additional_series_needed"] for entry in proposals)


def test_methodology_locator_requires_unique_evidence():
    paragraph = ("4.6.2.4 In practice, higher-level CPI indices are compiled as the weighted arithmetic mean "
                 "of item-level indices, using expenditure shares as weights.")
    source = {"file": "methodology-text-fixture", "sha256": "fixture"}
    evidence = methodology_reference(["Title", paragraph], source)
    assert evidence["evidence_status"] == "extracted" and evidence["page"] == 2
    assert methodology_reference([paragraph, paragraph], source)["evidence_status"] == "needs_review"
