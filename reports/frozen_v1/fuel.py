"""October 2026 hypothesis overlay. All lags are scenarios, never fitted effects."""
from datetime import date
from decimal import Decimal
from statistics import correlation
from . import graph

SOURCE = "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2336762&lang=1&reg=3"
MONTHS = [f"2026-{m:02d}" for m in range(5,11)]
WPI = dict(zip(MONTHS, "113.4 110.9 105.2 108.5 110.5 115.7".split()))
COMBINED = dict(zip(MONTHS, "136.8 120.2 114.8 120.3 141.9 148.6".split()))


def changes(series):
    """Month-on-month percent changes, excluding gaps and missing endpoints."""
    values = {}
    for key, value in series.items():
        d = date.fromisoformat(key + "-01")
        if value is not None:
            v = Decimal(value)
            if not v.is_finite() or v <= 0:
                raise ValueError("Indices must be finite and positive")
            values[d.year * 12 + d.month] = v
    return {m: float(100*(v/values[m-1]-1)) for m,v in values.items() if m-1 in values}


def diagnostic(source, target, lag):
    if lag < 0:
        raise ValueError("Negative lag")
    a,b = changes(source),changes(target)
    pairs = [(a[m],b[m+lag]) for m in sorted(a) if m+lag in b]
    r = None
    if len(pairs) >= graph.MIN_N_FOR_B:
        x,y = zip(*pairs)
        if len(set(x)) > 1 and len(set(y)) > 1:
            r = correlation(x,y)
    return dict(lag_months=lag, n_obs=len(pairs), correlation=r)


def overlay(base):
    g = base.copy()
    graph.add_external_node(g,"CRUDE","Crude oil (petroleum only)","No standalone observations")
    graph.add_external_node(g,"WPI_FUEL","WPI Fuel and Power",SOURCE)
    g.nodes["WPI_FUEL"].update(indices=WPI,base_year="2022-23")
    for u,v,reason in [
        ("CRUDE","WPI_FUEL","Crude input costs may affect wholesale petroleum products."),
        ("WPI_FUEL","04","Wholesale energy changes may reach household fuel bills."),
        ("WPI_FUEL","07","Motor fuel prices may affect transport costs.")]:
        if v not in g:
            raise graph.GraphError(f"Missing {v}")
        x = g.nodes[u].get("indices",{})
        y = WPI if v=="WPI_FUEL" else {m:t["index"] for m,t in g.nodes[v]["observations"].items()}
        checks = [diagnostic(x,y,lag) for lag in range(4)]
        graph.add_causal_edge(g,graph.CausalEdge(source=u,target=v,sign="+",lag_months=0,
            grade="C",n_obs=checks[0]["n_obs"],evidence=reason+" Series reference: "+SOURCE))
        g.edges[u,v,0].update(lag_basis="Same-month scenario, unestimated",checks=checks,
                              mechanism=reason,source_url=SOURCE)
    return g


def report(base):
    g = overlay(base)
    paths = graph.trace(g,"CRUDE","GENERAL")
    if len(paths)!=2 or any(p["weakest_grade"]!="C" for p in paths):
        raise graph.GraphError("Unexpected fuel paths")
    return dict(verdict="HYPOTHESIS_ONLY", paths=paths, min_pairs=graph.MIN_N_FOR_B,
                source=SOURCE,base_year="2022-23",fuel_indices=WPI,
                combined_crude_and_gas_indices=COMBINED,crude_only_indices={},
                fuel_yoy={"2026-09":"25.85","2026-10":"32.84"})
