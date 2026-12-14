"""Build a CPI domain catalog from an archived MoSPI release and executable rules."""
from calendar import month_name
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import re

from pypdf import PdfReader
from pydantic import BaseModel


# Each cue is intentionally narrow. A missing or ambiguous match stays unavailable.
CONCEPTS = (
    ("cpi_base", "CPI base period", r"PRESS RELEASE OF CONSUMER PRICE INDEX ON BASE \d{4}\s*=\s*100 FOR [A-Z]+,\s*\d{4}"),
    ("headline_yoy", "Headline year-on-year inflation", r"Year-on-year inflation rate based on All India Consumer Price Index \(CPI\)[^.]*?-?\d+(?:\.\d+)?%\s*\(Provisional\)\."),
    ("cfpi", "Consumer Food Price Index", r"Year-on-year inflation rate based on All India Consumer Food Price Index \(CFPI\)[^.]*?-?\d+(?:\.\d+)?%\s*\(Provisional\)\."),
    ("rounding", "Published rounding", r"Indices at all levels and inflation rates are compiled using the actual index values without rounding off\. However, the indices published are rounded off to two decimal places\."),
    ("fuel_reference_period", "Fuel price reference period", r"The reference period for price reporting for petrol, diesel and LPG prices are 15th of the corresponding month\."),
)


RULES = (
    {
        "id": "yoy",
        "measure": "Inflation from indices",
        "unit": "percent",
        "inputs": ["current index", "same series index 12 months earlier"],
        "formula": "100 × (current index / prior-year index − 1)",
        "constraints": ["Match category, geography, sector and base year", "Use the same calendar month one year earlier"],
        "implementation": "cpigraph.engine.yoy_pct",
    },
    {
        "id": "headline_reconstruction",
        "measure": "Reconstructed headline index",
        "unit": "index points",
        "inputs": ["division indices", "division basket weights in percent"],
        "formula": "Σ(weight_pct × division index) / 100",
        "constraints": ["Use the full basket for the same scope and edition", "Rounded inputs can leave a residual"],
        "implementation": "cpigraph.engine.rebuild_headline",
    },
    {
        "id": "division_contribution",
        "measure": "Division contribution to headline YoY",
        "unit": "percentage points",
        "inputs": ["division weight in percent", "current and prior-year division indices", "prior-year headline index"],
        "formula": "weight_pct × (division index − prior-year division index) / prior-year headline index",
        "constraints": ["Use a weighted CPI division", "Match geography, sector, base year and basket edition"],
        "implementation": "cpigraph.engine.contribution_pp",
    },
)


class ReleaseEvidence(BaseModel):
    file: str
    sha256: str
    page: int
    excerpt: str


class FoodMeasure(BaseModel):
    id: str
    label: str
    geography: str = "All India"
    sector: str = "Combined"
    base_year: int
    month: str
    published_yoy: Decimal
    units: dict[str, str]
    evidence: ReleaseEvidence


def release_edition(catalog):
    """Read the base year and reference month from the release heading."""
    supported = {row["id"]: row for row in catalog["concepts"] if row["status"] == "documented"}
    header = supported.get("cpi_base", {}).get("excerpt", "")
    edition = re.search(r"BASE (\d{4})\s*=\s*100 FOR ([A-Z]+),\s*(\d{4})", header)
    if edition is None:
        return {}
    base_year, month_label, year = edition.groups()
    months = {label.upper(): index for index, label in enumerate(month_name) if label}
    if month_label not in months:
        return {}
    month = f"{year}-{months[month_label]:02d}"
    return int(base_year), month


def food_measures(catalog):
    """Bind narrow, documented food measures to their supported operations."""
    edition = release_edition(catalog)
    if not edition:
        return {}
    base_year, month = edition
    year, number = month.split("-")
    month_label = month_name[int(number)]
    supported = {row["id"]: row for row in catalog["concepts"] if row["status"] == "documented"}
    cfpi_period = (
        rf"month of {month_label},\s*{year} over {month_label},\s*{int(year) - 1} "
        r"is (-?\d+(?:\.\d+)?)%\s*\(Provisional\)"
    )
    measures = {}
    row = supported.get("cfpi")
    if row and (match := re.search(cfpi_period, row["excerpt"], re.IGNORECASE)):
        measures["CFPI"] = FoodMeasure(
            id="CFPI", label="Consumer Food Price Index", base_year=base_year, month=month,
            published_yoy=Decimal(match[1]), units={"yoy": "percent"},
            evidence=ReleaseEvidence(**catalog["source"], page=row["page"], excerpt=row["excerpt"]),
        )
    rows = [row for row in catalog["division_annex"] if row["code"] == "01"]
    if len(rows) == 1 and rows[0]["label"].casefold() == "food and beverages":
        row = rows[0]
        measures["01"] = FoodMeasure(
            id="01", label=row["label"], base_year=base_year, month=month,
            published_yoy=Decimal(row["yoy"]), units={"yoy": "percent", "contribution": "percentage points"},
            evidence=ReleaseEvidence(**catalog["source"], page=row["page"], excerpt=row["excerpt"]),
        )
    return measures


def division_annex(pages, heading):
    """Read Combined figures from a scoped annex with or without weights."""
    if not heading:
        return []
    period = re.search(r"FOR ([A-Z]+),\s*(\d{4})", heading, re.IGNORECASE)
    if period is None:
        return []
    month, year = period.groups()
    header = re.compile(
        rf"Annexure\s*-\s*I\s+All India General \(Rural, Urban and Combined\) "
        rf"division wise indices and inflation for {month},\s*{year} \(Provisional\) "
        r"Division code Division name (Weights )?Index Inflation Rural Urban Comb\. Rural Urban Comb\.",
        re.IGNORECASE,
    )
    number = r"-?\d+\.\d+"
    divisions = []
    for page, content in enumerate(pages, 1):
        match_header = header.search(content)
        if match_header is None:
            continue
        weighted = bool(match_header[1])
        count = 6 if weighted else 5
        pattern = re.compile(rf"(?<!\S)(\d{{2}}) ([A-Z][^0-9]*?) ((?:{number} ){{{count}}}{number})(?![\d.])")
        table = content[match_header.end():].split("All India ", 1)[0].split("Note:", 1)[0]
        for match in pattern.finditer(table):
            code, label, values = match.groups()
            numbers = values.split()
            weight = numbers[0] if weighted else None
            index, yoy = numbers[-4], numbers[-1]
            divisions.append(dict(code=code, label=label, weight=weight, index=index, yoy=yoy,
                                  page=page, excerpt=match.group()))
    return divisions


def extract_release(path):
    """Extract exact text spans with page numbers and a fingerprint of the source."""
    pages, source = pdf_pages(path)
    link = path.with_suffix(".url")
    if link.is_file():
        source["url"] = link.read_text().strip()
    return release_catalog(pages, {**source, "kind": "pdf"})


def pdf_pages(path):
    data = path.read_bytes()
    reader = PdfReader(BytesIO(data))
    pages = [" ".join((page.extract_text() or "").split()) for page in reader.pages]
    return pages, {"file": path.name, "sha256": sha256(data).hexdigest()}


def national_summary(pages, edition):
    """Read both vintages from the scoped national CPI and CFPI table."""
    if not edition:
        return []
    _, current = edition
    year, month = map(int, current.split("-"))
    prior_year, prior_month = (year - 1, 12) if month == 1 else (year, month - 1)
    header = (rf"{month_name[prior_month]},\s*{prior_year} \(Final\) "
              rf"{month_name[month]},\s*{year} \(Provisional\) Rural Urban Combined Rural Urban Combined")
    number = r"-?\d+\.\d+"
    row = rf"((?:{number} ){{5}}{number})(?![\d.])"
    pattern = re.compile(rf"{header} Inflation \(%\) CPI \(General\) {row} CFPI {row} "
                         rf"Index CPI \(General\) {row} CFPI {row}", re.IGNORECASE)
    tables = [(page, match) for page, content in enumerate(pages, 1) for match in pattern.finditer(content)]
    if len(tables) != 1:
        return []
    page, table = tables[0]
    return [dict(code=code, month=period, vintage=vintage, yoy=table[rate].split()[column],
                 index=table[index].split()[column], page=page, excerpt=table.group())
            for period, vintage, column in ((f"{prior_year:04}-{prior_month:02}", "final", 2),
                                            (current, "provisional", 5))
            for code, rate, index in (("GENERAL", 1, 3), ("CFPI", 2, 4))]


def release_catalog(pages, source):
    """Extract concepts from normalized page text with its supplied provenance."""
    concepts = []
    for identifier, label, pattern in CONCEPTS:
        matches = [(page, match.group()) for page, content in enumerate(pages, 1)
                   for match in re.finditer(pattern, content)]
        record = {"id": identifier, "label": label, "status": "unavailable"}
        if len(matches) == 1:
            page, excerpt = matches[0]
            record.update(status="documented", page=page, excerpt=excerpt)
        else:
            record["reason"] = "No matching text" if not matches else "Multiple matching passages"
        concepts.append(record)
    heading = next(row.get("excerpt") for row in concepts if row["id"] == "cpi_base")
    divisions = division_annex(pages, heading)
    food = [row for row in divisions if row["code"] == "01" and row["label"] == "Food and beverages"]
    record = {"id": "food_and_beverages", "label": "Food and beverages · division 01", "status": "unavailable"}
    if len(food) == 1:
        record.update(status="documented", page=food[0]["page"], excerpt=food[0]["excerpt"])
    else:
        record["reason"] = "No unique match in the division annex"
    concepts.append(record)
    catalog = {
        "source": source,
        "concepts": concepts,
        "division_annex": divisions,
        "rules": RULES,
    }
    catalog["national_summary"] = national_summary(pages, release_edition(catalog))
    return catalog
