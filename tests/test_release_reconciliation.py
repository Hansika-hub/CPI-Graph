from copy import deepcopy
from pathlib import Path

import pytest

from cpigraph.cpi_domain import extract_release, food_measures
from cpigraph.domain_revisions import compare_measure, events, measure_versions, save_decision
from cpigraph.domain_sources import audit_division_sources
from cpigraph.release_reconciliation import read_release_extract, reconcile_releases
from cpigraph.history_semantic import answer_food

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "real"
ARCHIVE = ROOT / "history" / "sources.zip"


@pytest.fixture(scope="module")
def inputs():
    october = extract_release(DATA / "october-release.pdf")
    september = read_release_extract(DATA / "2026-09-release-extract.json")
    versions = measure_versions([october, september], ARCHIVE)
    releases = reconcile_releases([october, september], ARCHIVE)
    audit = audit_division_sources(october, food_measures(october), ARCHIVE, DATA / "Annex_5.3.xlsx")
    weight = next(row for row in audit if row["id"] == "division_01_weight")
    return versions, releases, weight


def test_release_reconciliation_provenance_and_precision(inputs):
    _, releases, _ = inputs
    september = releases["2026-09"]
    for code, expected in (("GENERAL", "5.54"), ("CFPI", "7.74")):
        observations = september[code]["published"]
        assert [(obs["vintage"], obs["yoy"]) for obs in observations] == [("final", expected), ("provisional", expected)]
        assert [obs["evidence"]["kind"] for obs in observations] == ["pdf", "transcribed_extract"]
        assert all(len(obs["evidence"]["sha256"]) == 64 for obs in observations)
    disagreement = september["09"]
    assert disagreement["review_status"] == "needs_review"
    assert disagreement["published"][0]["api_comparison"]["yoy"] == {"status": "disagreement", "difference": "0.01"}
    assert disagreement["api"][0]["vintage"] == "unspecified"
    october = releases["2026-10"]["GENERAL"]
    assert october["published"][0]["yoy"] == october["api"][0]["yoy"] == "6.09"
    assert october["calculated_yoy"]["value"] == "6.08"
    assert all(ref["locator"].startswith("$.data[") and ref["url"] for ref in october["calculated_yoy"]["inputs"])


@pytest.mark.parametrize(("question", "expected"), [
    ("Food inflation for October 2026", "Which measure"),
    ("Final CFPI inflation for September 2026", "7.74% published YoY (final)"),
    ("Provisional CFPI inflation for September 2026", "7.74% published YoY (provisional)"),
    ("Food and beverages inflation in September 2026", "7.36% published YoY (provisional)"),
    ("Food and beverages inflation in October 2026", "8.51% published YoY (provisional)"),
    ("Food and beverages contribution in October 2026", "+3.1316 percentage points"),
])
def test_food_answers(question, expected, inputs):
    versions, releases, weight = inputs
    answer, sources = answer_food(question, versions, [], releases, weight)
    assert expected in answer
    if "Which measure" in expected:
        assert sources == []
    else:
        assert "Definition review · needs review" in answer
        assert all(ref["locator"] and ref["sha256"] for ref in sources)
    if "contribution" in question:
        assert {ref["role"] for ref in sources} == {
            "Current division index", "Prior-year division index", "Prior-year headline index", "Division weight (%)",
        }
        assert any(source["locator"].startswith("5.3a!") for source in sources)


@pytest.mark.parametrize(("question", "error"), [
    ("CFPI inflation in October 2026 for Tamil Nadu", "All India Combined"),
    ("Final CFPI inflation in October 2026", "unique final release observation"),
    ("CFPI contribution in October 2026", "no division contribution rule"),
    ("Food and beverages contribution in December 2026", "do not cover"),
])
def test_out_of_scope_and_vintage_guardrails(question, error, inputs):
    versions, releases, weight = inputs
    with pytest.raises(ValueError, match=error):
        answer_food(question, versions, [], releases, weight)


def test_missing_weight_blocks_contribution(inputs):
    versions, releases, weight = inputs
    with pytest.raises(ValueError, match="verified against the methodology"):
        answer_food("Food and beverages contribution in October 2026",
                    versions, [], releases, {**weight, "status": "needs_review"})


def test_review_is_definition_specific_and_rejection_blocks_answer(inputs, tmp_path):
    versions, releases, weight = inputs
    store = tmp_path / "review.sqlite"
    initial = versions["2026-09"]["CFPI"]
    save_decision(store, initial, "approved", "Test reviewer", "Definition verified")
    changed_observation = deepcopy(versions)
    changed_observation["2026-09"]["CFPI"]["published_yoy"] = "7.75"
    assert compare_measure(changed_observation, "CFPI", "2026-09", events(store))[2] == "approved"
    assert compare_measure(changed_observation, "CFPI", "2026-10", events(store))[2] == "carried_forward"
    save_decision(store, versions["2026-10"]["CFPI"], "rejected", "Test reviewer", "Needs clarification")
    with pytest.raises(ValueError, match="rejected"):
        answer_food("CFPI inflation in October 2026", versions, events(store), releases, weight)
