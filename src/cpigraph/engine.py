"""Exact contribution engine.

For a fixed-weight arithmetic index, headline_t = sum(w_i * I_i,t) / 100 (weights in percent), so
  headline YoY % = sum_i  w_i * (I_i,t - I_i,t-12) / headline_t-12
and each term is division i's contribution in percentage points.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, getcontext

from . import db

getcontext().prec = 28
DEFAULT_TOL_PP = Decimal("0.02")      # tolerance on the YoY residual, percentage points
DEFAULT_TOL_INDEX = Decimal("0.01")   # tolerance when rebuilding the headline index


class MissingEvidence(Exception):
    def __init__(self, missing: list[tuple[str, str]]):
        self.missing = missing
        super().__init__("missing observations: " + ", ".join(f"{c}@{m}" for c, m in missing))


class WeightsUnavailable(Exception):
    pass


def prev_year(month: str) -> str:
    y, m = month.split("-")
    return f"{int(y) - 1:04d}-{m}"


def yoy_pct(cur: Decimal, prev: Decimal) -> Decimal:
    return (cur / prev - 1) * 100


def contribution_pp(weight, current, prior, prior_headline):
    return weight * (current - prior) / prior_headline


@dataclass
class Breakdown:
    month: str
    headline_yoy: Decimal
    contributions: dict[str, Decimal]
    residual: Decimal
    tol: Decimal
    observations: list[db.Obs] = field(default_factory=list)

    @property
    def reconciled(self) -> bool:
        return abs(self.residual) <= self.tol

    @property
    def provisional(self) -> bool:
        return any(o.status == "provisional" for o in self.observations)


def _division_weights(conn, geography, sector, base_year):
    weights = db.get_weights(conn, geography, sector, base_year)
    divs = db.division_codes(conn)
    absent = [c for c in divs if c not in weights]
    if not divs or absent:
        raise WeightsUnavailable(f"no weights for divisions {absent or '(none defined)'}")
    return {c: weights[c][0] for c in divs}


def contribution_breakdown(conn, geography, sector, base_year, month, tol=DEFAULT_TOL_PP) -> Breakdown:
    w = _division_weights(conn, geography, sector, base_year)
    head = db.headline_code(conn)
    need = [(c, m) for c in [head, *w] for m in (month, prev_year(month))]
    got, missing = {}, []
    for c, m in need:
        o = db.get_obs(conn, geography, sector, base_year, c, m)
        (got.__setitem__((c, m), o) if o else missing.append((c, m)))
    if missing:
        raise MissingEvidence(missing)
    h_cur, h_prev = got[(head, month)].index, got[(head, prev_year(month))].index
    contribs = {c: contribution_pp(w[c], got[(c, month)].index, got[(c, prev_year(month))].index, h_prev) for c in w}
    headline_yoy = yoy_pct(h_cur, h_prev)
    return Breakdown(month, headline_yoy, contribs, sum(contribs.values()) - headline_yoy, tol, list(got.values()))


def rebuild_headline(conn, geography, sector, base_year, month) -> tuple[Decimal, Decimal, Decimal]:
    """(rebuilt from weights, published, difference). Catches misread weights."""
    w = _division_weights(conn, geography, sector, base_year)
    head = db.headline_code(conn)
    pub = db.get_obs(conn, geography, sector, base_year, head, month)
    divs = {c: db.get_obs(conn, geography, sector, base_year, c, month) for c in w}
    missing = [(head, month)] * (pub is None) + [(c, month) for c, o in divs.items() if o is None]
    if missing:
        raise MissingEvidence(missing)
    rebuilt = sum(w[c] * divs[c].index for c in w) / 100
    return rebuilt, pub.index, rebuilt - pub.index


def reconcile_all(conn, geography, sector, base_year, tol=DEFAULT_TOL_INDEX) -> list[dict]:
    """Residual table over every month that has complete data (goes in the report)."""
    head = db.headline_code(conn)
    months = [r[0] for r in conn.execute(
        "SELECT DISTINCT ref_month FROM observation WHERE category_code=? AND geography=? AND sector=? "
        "AND base_year=? ORDER BY ref_month", (head, geography, sector, base_year))]
    rows = []
    for m in months:
        try:
            rebuilt, pub, diff = rebuild_headline(conn, geography, sector, base_year, m)
            rows.append({"month": m, "rebuilt": rebuilt, "published": pub, "diff": diff, "ok": abs(diff) <= tol})
        except MissingEvidence as e:
            rows.append({"month": m, "error": str(e), "ok": False})
    return rows
