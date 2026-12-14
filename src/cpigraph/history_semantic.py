"""Answer bounded food questions with reviewed definitions and traceable observations."""
from calendar import month_name
from decimal import Decimal
import re

from cpigraph.domain_revisions import compare_measure
from cpigraph.domain_sources import decimal
from cpigraph.engine import contribution_pp


def one_index(observations):
    index = decimal(observations[0]["index"]) if len(observations) == 1 else None
    if index is None or index <= 0:
        raise ValueError("A unique positive archived index is required for each calculation input.")
    return index, observations[0]["evidence"]


def answer_food(question, versions, review_events, reconciled, weight_claim):
    query = question.strip().lower().rstrip("?.").strip()
    if re.search(r"\b(tamil nadu|rural|urban)\b", query):
        raise ValueError("This release evidence covers All India Combined.")
    match = re.fullmatch(
        r"(?:what (?:was|is) )?(?:(final|provisional) )?"
        r"(food|cfpi|consumer food price index|food and beverages)"
        r"(?: (inflation|contribution(?: to headline inflation)?))?"
        r"(?: in| for)? ([a-z]+) (\d{4})(?: (?:for )?all india combined)?",
        query,
    )
    if match is None:
        raise ValueError("Ask for food inflation, CFPI inflation, or Food and beverages contribution with a month and year.")
    vintage, label, operation, month, year = match.groups()
    months = {name.lower(): index for index, name in enumerate(month_name) if name}
    period = f"{year}-{months[month]:02d}" if month in months else None
    records = versions.get(period, {})
    if label == "food" and ({"01", "CFPI"} & records.keys()):
        return "Which measure do you mean: Consumer Food Price Index (CFPI) or Food and beverages (division 01)?", []
    code = "01" if label == "food and beverages" else "CFPI"
    if code not in records or code not in reconciled.get(period, {}):
        raise ValueError("The archived releases do not cover that measure and month.")
    _, _, status, _ = compare_measure(versions, code, period, review_events)
    if status == "rejected":
        raise ValueError("The measure definition was rejected for this month.")
    definition = records[code]["definition"]
    operation = "contribution" if operation and operation.startswith("contribution") else "yoy"
    if operation not in definition["units"]:
        raise ValueError(f"{definition['label']} has no division contribution rule.")

    record = reconciled[period][code]
    context = f"{definition['label']} · {period} · All India Combined · base {definition['base_year']}"
    review = f"Definition review · {status.replace('_', ' ')}."
    if operation == "yoy":
        editions = record["published"]
        chosen = vintage or editions[0]["vintage"]
        entries = [edition for edition in editions if edition["vintage"] == chosen]
        if len(entries) != 1:
            raise ValueError(f"A unique {chosen} release observation is unavailable.")
        published = entries[0]
        sources = [dict(published["evidence"], role=f"Published {chosen} YoY", value=published["yoy"])]
        if record["review_status"] == "needs_review":
            review += " The source comparison needs review."
        return f"{context} · {published['yoy']}% published YoY ({chosen}). {review}", sources

    if vintage:
        raise ValueError("A contribution is calculated from archived indices with unspecified release status.")
    if not weight_claim or weight_claim["status"] != "matched":
        raise ValueError("A division weight verified against the methodology workbook is required.")
    weight = decimal(weight_claim.get("published_value"))
    if weight is None or not Decimal(0) < weight <= Decimal(100):
        raise ValueError("The verified division weight is unavailable.")
    current, current_ref = one_index(record["api"])
    prior, prior_ref = one_index(record["previous_api"])
    headline, headline_ref = one_index(reconciled[period]["GENERAL"]["previous_api"])
    value = contribution_pp(weight, current, prior, headline)
    sources = [
        dict(current_ref, role="Current division index", value=str(current)),
        dict(prior_ref, role="Prior-year division index", value=str(prior)),
        dict(headline_ref, role="Prior-year headline index", value=str(headline)),
        *[dict(source, file=source["source"], role="Division weight (%)", value=str(weight))
          for source in weight_claim["sources"]],
    ]
    return f"{context} · {value:+.4f} percentage points of headline YoY inflation (calculated). {review}", sources
