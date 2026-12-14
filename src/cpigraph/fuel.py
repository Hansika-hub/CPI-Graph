"""October 2026 hypothesis overlay. All lags are scenarios, never fitted effects."""
from datetime import date
from decimal import Decimal
from statistics import NormalDist, correlation, mean, pstdev
from math import atanh, tanh, sqrt
from . import graph

from contextlib import closing
from pathlib import Path
import sqlite3

SOURCE = "https://eaindustry.nic.in/indx_download_2223/wpi_monthly_index_202611.xlsx"
RETAIL_ROUTES = (
    ("petrol", "1202010002", "07.2.2.2.1.01"),
    ("diesel", "1202010005", "07.2.2.1.1.01"),
    ("lpg_and_piped_gas", "1202010001", "04.5.2.2.1.01"),
)


def retail_fuel_evidence(con, cutoff):
    """Compare monthly changes in the mapped wholesale and retail series."""
    rows = []
    for _, wholesale_code, retail_code in RETAIL_ROUTES:
        wholesale = con.execute("SELECT name FROM wpi WHERE code=? LIMIT 1", (wholesale_code,)).fetchone()
        retail = con.execute("SELECT name FROM category WHERE code=?", (retail_code,)).fetchone()
        if wholesale is None or retail is None:
            continue
        upstream = dict(con.execute("SELECT month,idx FROM wpi WHERE code=? AND month<=?", (wholesale_code, cutoff)))
        downstream = dict(con.execute("SELECT month,idx FROM cpi WHERE code=? AND month<=?", (retail_code, cutoff)))
        result = diagnostic(upstream, downstream, 0)
        rows.append({"WPI series": wholesale[0], "CPI item": retail[0], "Paired monthly changes": result["n_obs"],
                     "Correlation": result["correlation"]})
    return rows

def series():
    path=Path(__file__).resolve().parents[2]/"history/history.sqlite"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as con:
        result={}
        for table,key,code in [
            ("wpi","CRUDE","1204010001"),("wpi","WPI_FUEL","1200000000"),
            ("wpi","COMBINED","1204000000"),("cpi","04","04"),("cpi","07","07")]:
            result[key]=dict(con.execute(f"SELECT month,idx FROM {table} WHERE code=? ORDER BY month",(code,)))
            if not result[key]:
                raise graph.GraphError(f"Missing history for {key}")
        return result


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


def diagnostic(source, target, lag, *, comparisons=24):
    if lag < 0:
        raise ValueError("Negative lag")
    a,b = changes(source),changes(target)
    months = [m for m in sorted(a) if m+lag in b]
    pairs = [(a[m],b[m+lag]) for m in months]
    r = None
    if len(pairs) >= graph.MIN_N_FOR_B:
        x,y = zip(*pairs)
        if len(set(x)) > 1 and len(set(y)) > 1:
            r = correlation(x,y)
    # Bonferroni over six links and four lags. Approximate Fisher interval
    # uses a Bartlett HAC variance with three monthly lags and an IID floor.
    low = high = None
    if r is not None:
        if abs(r) >= 1:
            low = high = r
        else:
            mx,my,sx,sy=mean(x),mean(y),pstdev(x),pstdev(y)
            scores={}
            for m,(left,right) in zip(months,pairs):
                u,v=(left-mx)/sx,(right-my)/sy
                scores[m]=(u*v-r*(u*u+v*v)/2)/(1-r*r)
            n=len(pairs)
            variance=sum(v*v for v in scores.values())
            for h in (1,2,3):
                variance+=2*(1-h/4)*sum(v*scores.get(m-h,0) for m,v in scores.items())
            se=sqrt(max(1/(n-3),variance/(n*n)))
            margin = NormalDist().inv_cdf(1 - .05 / (2 * comparisons)) * se
            low, high = tanh(atanh(r)-margin), tanh(atanh(r)+margin)
    return dict(lag_months=lag, n_obs=len(pairs), correlation=r, ci_low=low, ci_high=high)


def association_grade(check):
    return graph.grade_for(check["n_obs"],check["ci_low"] is not None and check["ci_low"]>0)


def overlay(base):
    g = base.copy()
    data=series()
    end = max(g.nodes["GENERAL"].get("observations",{}),default=None)
    if end:
        data={key:{m:v for m,v in values.items() if m<=end} for key,values in data.items()}
    graph.add_external_node(g,"CRUDE","Crude oil (petroleum only)",SOURCE)
    graph.add_external_node(g,"WPI_FUEL","WPI Fuel and Power",SOURCE)
    for key in ("WPI_FUEL","CRUDE"):
        g.nodes[key].update(indices=data[key],base_year="2022-23")
    for u,v,reason in [
        ("CRUDE","WPI_FUEL","Crude input costs may affect wholesale petroleum products."),
        ("WPI_FUEL","04","Wholesale energy changes may reach household fuel bills."),
        ("WPI_FUEL","07","Motor fuel prices may affect transport costs.")]:
        if v not in g:
            raise graph.GraphError(f"Missing {v}")
        x,y=data[u],data[v]
        checks = [diagnostic(x,y,lag) for lag in range(4)]
        # Store a descriptive association only for the declared same-month
        # comparison. Other lags are sensitivity analyses, never a fitted lag.
        primary = checks[0]
        grade = association_grade(primary)
        graph.add_causal_edge(g,graph.CausalEdge(source=u,target=v,sign="+",lag_months=0,
            grade=grade,n_obs=checks[0]["n_obs"],evidence=reason+" Series reference: "+SOURCE))
        g.edges[u,v,0].update(lag_basis="Declared contemporaneous association screen",checks=checks,
                              mechanism=reason,source_url=SOURCE)
    return g


def report(base):
    g = overlay(base)
    paths = graph.trace(g,"CRUDE","GENERAL")
    if not paths:
        raise graph.GraphError("Unexpected fuel paths")
    return dict(verdict="HYPOTHESIS_ONLY" if paths[0]["weakest_grade"]=="C" else "ASSOCIATION", paths=paths, min_pairs=graph.MIN_N_FOR_B,
                source=SOURCE,base_year="2022-23",fuel_indices=g.nodes["WPI_FUEL"]["indices"],
                combined_crude_and_gas_indices=series()["COMBINED"],crude_only_indices=g.nodes["CRUDE"]["indices"],
                fuel_yoy={m:f"{100*(Decimal(v)/Decimal(prior)-1):.2f}" for m,v in g.nodes["WPI_FUEL"]["indices"].items() if (prior:=g.nodes["WPI_FUEL"]["indices"].get(str(int(m[:4])-1)+m[4:]))})
