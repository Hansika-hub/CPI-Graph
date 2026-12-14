"""Typed tools: measure resolution and claim verdicts."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from . import db
from .engine import (MissingEvidence, WeightsUnavailable, contribution_breakdown, prev_year, yoy_pct)

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
Verdict = Literal["SUPPORTED", "PARTLY", "NOT_SUPPORTED", "CANNOT_VERIFY"]


class DriverClaimArgs(BaseModel):
    geography: str
    sector: str
    base_year: int
    category_code: str
    from_month: str
    to_month: str

    @field_validator("from_month", "to_month")
    @classmethod
    def _month(cls, v):
        if not MONTH.match(v):
            raise ValueError("month must be YYYY-MM")
        return v

    @model_validator(mode="after")
    def _order(self):
        if self.from_month >= self.to_month:
            raise ValueError("from_month must be before to_month")
        return self


@dataclass
class VerdictResult:
    verdict: Verdict
    reason: str
    headline_change_pp: Decimal | None = None
    category_change_pp: Decimal | None = None
    share_of_change: Decimal | None = None
    ranking: list[tuple[str, Decimal]] = field(default_factory=list)
    provisional: bool = False
    missing: list[tuple[str, str]] = field(default_factory=list)


def resolve_measure(conn, term: str) -> list[dict]:
    """Candidate categories for a term. More than one candidate means the caller must disambiguate."""
    t = term.strip().lower()
    out = []
    for code, c in db.categories(conn).items():
        names = {c["name"].lower(), code.lower(), *[a.strip().lower() for a in c["aliases"].split(";") if a.strip()]}
        if t in names:
            out.append({"category_code": code, "name": c["name"], "kind": c["kind"]})
    return out


def check_driver_claim(conn, args: DriverClaimArgs) -> VerdictResult:
    g = (args.geography, args.sector, args.base_year)
    try:
        a = contribution_breakdown(conn, *g, args.from_month)
        b = contribution_breakdown(conn, *g, args.to_month)
    except MissingEvidence as e:
        return VerdictResult("CANNOT_VERIFY", f"required observations are missing: {e}", missing=e.missing)
    except WeightsUnavailable as e:
        return VerdictResult("CANNOT_VERIFY", str(e))
    if not (a.reconciled and b.reconciled):
        return VerdictResult("CANNOT_VERIFY",
                             f"breakdown does not reconcile (residuals {a.residual:.4f} and {b.residual:.4f} pp)")
    if args.category_code not in b.contributions:
        return VerdictResult("CANNOT_VERIFY", f"{args.category_code} is not a division; resolve the measure first")
    d_head = b.headline_yoy - a.headline_yoy
    deltas = {c: b.contributions[c] - a.contributions[c] for c in b.contributions}
    ranking = sorted(deltas.items(), key=lambda kv: kv[1], reverse=True)
    mine = deltas[args.category_code]
    prov = a.provisional or b.provisional
    base = dict(headline_change_pp=d_head, category_change_pp=mine, ranking=ranking, provisional=prov)
    if d_head <= 0:
        return VerdictResult("NOT_SUPPORTED", "headline inflation did not rise over the period", **base)
    share = mine / d_head
    base["share_of_change"] = share
    resolution = Decimal("0.01")  # declared materiality for qualitative driver claims, in pp
    if abs(mine) <= resolution and mine > 0:
        return VerdictResult("NOT_SUPPORTED", "positive estimate below the reporting threshold for a driver claim", **base)
    if mine <= 0:
        return VerdictResult("NOT_SUPPORTED", "this division's contribution did not rise", **base)
    if ranking[0][0] == args.category_code:
        return VerdictResult("SUPPORTED", "largest upward contributor to the change in headline inflation", **base)
    return VerdictResult("PARTLY", "this division’s contribution rose and another division contributed more", **base)


def compare_published_rate(conn, geography, sector, base_year, term: str, month: str, claimed_pct: Decimal) -> list[dict]:
    """Check a claimed YoY rate against every category the term could mean."""
    out = []
    for cand in resolve_measure(conn, term):
        cur = db.get_obs(conn, geography, sector, base_year, cand["category_code"], month)
        prev = db.get_obs(conn, geography, sector, base_year, cand["category_code"], prev_year(month))
        if cur is None or prev is None:
            out.append({**cand, "yoy": None, "matches": False, "note": "missing observation"})
            continue
        y = yoy_pct(cur.index, prev.index)
        out.append({**cand, "yoy": y, "matches": abs(y - claimed_pct) <= Decimal("0.05"), "provisional": cur.status == "provisional"})
    return out
