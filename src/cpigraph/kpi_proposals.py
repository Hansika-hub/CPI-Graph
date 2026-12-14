"""Extract a reviewable CPI YoY rule from the approved release FAQ."""
import re

from .cpi_domain import RULES


YOY_EVIDENCE = {
    "source": "https://www.mospi.gov.in/uploads/latestreleasesfiles/1770893247472-Press%20Relase%20of%20CPI%20for%20Jan26.pdf#page=16",
    "locator": "January 2026 CPI release, Annexure V, CPI FAQ",
    "excerpt": "Inflation is calculated as the year-on-year percentage change in CPI.",
}
YOY_DEFINITION = re.compile(
    r"Inflation is calculated as the year-on-year percentage change in CPI\.",
    re.IGNORECASE,
)


def propose_yoy_rule(evidence=None):
    """Recognize the supported definition and map its terms to a known rule."""
    evidence = dict(YOY_EVIDENCE if evidence is None else evidence)
    excerpt = " ".join(evidence["excerpt"].split())
    if not YOY_DEFINITION.fullmatch(excerpt):
        return {"status": "unrecognized", "evidence": evidence}

    rule = next(row for row in RULES if row["id"] == "yoy")
    return {
        "status": "draft",
        "evidence": evidence,
        "extracted": {
            "measure": "CPI inflation",
            "operation": "percentage change",
            "comparison_months": 12,
            "unit": "percent",
        },
        "matched_rule": {
            "id": rule["id"],
            "formula": rule["formula"],
            "inputs": rule["inputs"],
            "implementation": rule["implementation"],
        },
        "curated_constraints": rule["constraints"],
    }


def published_yoy(draft):
    """Resolve a checked CPI definition to the registered Python calculator."""
    from .engine import yoy_pct

    expected = propose_yoy_rule()
    if (draft.get("matched_rule") != expected["matched_rule"]
            or draft.get("extracted") != expected["extracted"]
            or draft.get("release_check", {}).get("status") != "passed"):
        raise ValueError("The published CPI YoY rule does not match a verified calculator.")
    return draft["extracted"]["comparison_months"], yoy_pct
