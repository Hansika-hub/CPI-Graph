"""Plain-data helpers for the UI, kept free of Streamlit so they can be tested."""
from __future__ import annotations

from decimal import Decimal

from . import db
from .engine import contribution_breakdown


def waterfall_data(conn, geography, sector, base_year, from_month, to_month) -> dict:
    """Headline YoY at from_month -> per-division change in contribution -> headline YoY at to_month."""
    a = contribution_breakdown(conn, geography, sector, base_year, from_month)
    b = contribution_breakdown(conn, geography, sector, base_year, to_month)
    names = {c: r["name"] for c, r in db.categories(conn).items()}
    steps = sorted(((c, names[c], b.contributions[c] - a.contributions[c]) for c in b.contributions),
                   key=lambda t: t[2], reverse=True)
    residual = b.headline_yoy - a.headline_yoy - sum(s[2] for s in steps)
    return {"start": a.headline_yoy, "end": b.headline_yoy, "steps": steps, "residual": residual,
            "provisional": a.provisional or b.provisional}


def evidence_rows(conn, geography, sector, base_year, from_month, to_month) -> list[dict]:
    """One row per division: weight, source page, and the four index values behind the breakdown."""
    from .engine import prev_year
    w = db.get_weights(conn, geography, sector, base_year)
    rows = []
    for code in db.division_codes(conn):
        o = {m: db.get_obs(conn, geography, sector, base_year, code, m)
             for m in (prev_year(from_month), from_month, prev_year(to_month), to_month)}
        last = o[to_month]
        rows.append({"division": code, "weight": str(w[code][0]), "source_page": w[code][2],
                     **{m: (str(v.index) if v else "MISSING") for m, v in o.items()},
                     "status": last.status if last else "", "release": last.release_id if last else ""})
    return rows
