"""Bridge two adjacent YoY rates using the same division weights at both dates."""
from decimal import Decimal as D
from cpigraph.engine import contribution_pp, prev_year, yoy_pct
from cpigraph.history_qa import previous

BASKET_RESIDUAL_LIMIT_PP = D("0.04")
ROUTE_DIFFERENCE_LIMIT_PP = D("0.01")


def explain(conn, end):
    start = previous(end, 1)
    months = (start, end, prev_year(start), prev_year(end))
    rows = conn.execute("""
        SELECT c.code,c.name,c.weight_pct,o.month,o.idx FROM category c
        JOIN cpi o USING (code) WHERE (c.level='division' OR c.code='GENERAL')
        AND o.month IN (?,?,?,?)""", months)
    data = {}
    weights = {}
    for code,name,w,month,idx in rows:
        if idx is not None:
            data.setdefault(code,{})[month] = D(idx)
        if code != "GENERAL":
            weights[code] = (name,D(w)) if w else (name,None)
    if (sum((w or D(0)) for _,w in weights.values()) != 100 or
        any(w is None for _,w in weights.values()) or
        any(set(data.get(c,{})) != set(months) for c in ["GENERAL",*weights])):
        raise ValueError("A complete weighted basket and both year-ago months are required.")
    head = data["GENERAL"]
    h0,h1,b0,b1 = (head[m] for m in months)
    net = yoy_pct(h1,b1)-yoy_pct(h0,b0)
    result = []
    for code,(name,w) in weights.items():
        p,q,x,y = (data[code][m] for m in months)
        # Update the comparison base first, then the current observation.
        initial = contribution_pp(w,p,x,b0)
        counterfactual = contribution_pp(w,p,y,b1)
        final = contribution_pp(w,q,y,b1)
        result.append(dict(code=code,division=name,momentum_pp=final-counterfactual,
            base_effect_pp=counterfactual-initial,delta_pp=final-initial,
            current_mom_pct=yoy_pct(q,p),year_ago_mom_pct=yoy_pct(y,x)))
    gross=sum(max(D(0),r["delta_pp"]) for r in result)
    residual=net-sum(r["delta_pp"] for r in result)
    for r in result:
        r["share_net_pct"]=100*r["delta_pp"]/net if net else None
        r["share_gross_rises_pct"]=100*max(D(0),r["delta_pp"])/gross if gross else None
    return dict(net_pp=net,residual_pp=residual,current_mom_pct=yoy_pct(h1,h0),
                year_ago_mom_pct=yoy_pct(b1,b0),rows=result)


def checked_explanation(conn, end):
    """Check the division bridge using the full precision item-derived weights."""
    from cpigraph.scoped import division_bridge

    primary = explain(conn, end)
    net, _, rows = division_bridge(conn, "All India", "Combined", end)
    by_code = {row["code"]: row["delta_pp"] for row in rows}
    if abs(primary["residual_pp"]) > BASKET_RESIDUAL_LIMIT_PP:
        raise ValueError("The division totals do not reconcile to headline CPI.")
    if (primary["net_pp"] != net or set(by_code) != {row["code"] for row in primary["rows"]}
            or any(abs(row["delta_pp"] - by_code[row["code"]]) > ROUTE_DIFFERENCE_LIMIT_PP
                   for row in primary["rows"])):
        raise ValueError("Published division weights and full precision item weights produced different results.")
    return primary
