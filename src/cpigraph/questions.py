"""Produce evidence cards for the fixed September–October comparison."""
from decimal import Decimal as D
from . import db, engine, graph, fuel, official
from .agent import Investigator
from .llm import OfflineLLM


def check(conn, g, facts):
    """Independently recompute the claimed changes using source rows and weights."""
    scope = official.SCOPE
    weights = db.get_weights(conn, *scope)
    if len(weights)!=12 or abs(sum(v[0] for v in weights.values())-100)>D('.05'):
        raise ValueError("Incomplete basket")
    def read(c,m):
        obs=db.get_obs(conn,*scope,c,m)
        if not obs:
            raise ValueError(f"Missing {c} in {m}")
        return obs.index
    def values(m):
        prev=engine.prev_year(m)
        base=read("GENERAL",prev)
        headline=100*(read("GENERAL",m)-base)/base
        contributions={}
        for c,(weight,rid,page) in weights.items():
            edge=g.edges[c,"GENERAL",0]
            if (edge["weight"],edge["grade"],edge["release_id"],edge["source"])!=(weight,"A",rid,page):
                raise ValueError("Graph and weights disagree")
            contributions[c]=engine.contribution_pp(weight,read(c,m),read(c,prev),base)
        if abs(sum(contributions.values())-headline)>engine.DEFAULT_TOL_PP:
            raise ValueError("Contribution mismatch")
        return headline,contributions
    a,x=values("2026-09")
    b,y=values("2026-10")
    delta={c:y[c]-x[c] for c in x}
    top=max(delta,key=delta.get)
    if top!="01" or b<=a or facts.get("verdict")!="SUPPORTED" or facts.get("category_code")!=top:
        raise ValueError("Driver claim failed")
    if facts["numbers"]!={"headline_change_pp":f"{b-a:.2f}","category_change_pp":f"{delta[top]:.2f}"}:
        raise ValueError("Investigator numbers disagree")
    return b-a,delta[top],x[top],y[top]


def delta_values(conn):
    a,b = [engine.contribution_breakdown(conn,*official.SCOPE,m) for m in ("2026-09","2026-10")]
    return [v-a.contributions[k] for k,v in b.contributions.items()]


def cards(conn,base):
    g=fuel.overlay(base)
    agent=Investigator(conn,g,OfflineLLM(),*official.SCOPE)
    result=agent.run("Did food drive the rise in headline inflation from September to October 2026?")
    rise,food,sep,october=check(conn,g,result.facts)
    gross = sum(max(D(0), value) for value in delta_values(conn))
    causal=agent.run("Did crude oil cause the rise in October 2026?")
    paths=graph.trace(g,"CRUDE","GENERAL")
    if (causal.verdict not in {"HYPOTHESIS_ONLY","ASSOCIATION"} or causal.facts["paths"]!=paths
            or {p["edges"][1]["to"] for p in paths}!={"04","07"}
            or any(p["edges"][-1]["grade"]!="A" for p in paths)):
        raise ValueError("Unverified fuel path")
    def card(verdict,answer,evidence,limit,tab):
        return dict(verdict=verdict,answer=answer,evidence=evidence,limit=limit,tab=tab)
    proof=(f"Food and beverages → headline CPI · Grade A. October contribution {october:.4f} minus "
           f"September {sep:.4f} = {food:.4f} percentage points. All 12 divisions reconcile in both months.")
    limit="The calculation uses rounded indices. It measures contributions, not the reasons prices changed."
    out={
        "why":card("SUPPORTED",f"Food and beverages made the largest contribution to the rise in annual inflation. It added {food:.3f} of the {rise:.3f} percentage-point increase calculated from indices.",proof,limit,1),
        "food":card("SUPPORTED",f"Yes. Food and beverages accounted for {100*food/rise:.1f}% of the net increase and {100*food/gross:.1f}% of gross upward contributions.",proof,limit,1),
        "oil":card(causal.verdict.replace("_"," "),"The evidence cannot establish that crude oil drove the increase.",
                   "Crude petroleum → wholesale fuel and power → housing or transport → headline CPI. The final step uses the division weight.",
                   f"Matched monthly changes along the first route: {paths[0]['edges'][0]['n_obs']} upstream and {paths[0]['edges'][1]['n_obs']} downstream.",3),
        "ambiguous":card("CLARIFY","Which food measure do you mean?","CFPI measures consumer food prices. Food and beverages is a weighted CPI division.","Choose a measure before comparing rates or contributions.",0),
        "aggregate":card("CANNOT VERIFY","CFPI has no direct basket weight in this graph.","Only the food and beverages division has an arithmetic path to headline CPI.","Use the division to check contributions.",0)}
    for month,(status,measures) in official.TABLE.items():
        for code,(index,rate) in measures.items():
            row=conn.execute("SELECT yoy_pct FROM published_rates WHERE release_id=? AND category_code=? AND ref_month=?",(official.RELEASE,code,month)).fetchone()
            if not row or row[0]!=rate or db.get_obs(conn,*official.SCOPE,code,month).index!=D(index):
                raise ValueError("Published rate mismatch")
            out[code+month]=card("PUBLISHED",f"{base.nodes[code]['name']} inflation was {rate}% year on year in {month} ({status}).",
                f"MoSPI · October release · page 1. Combined index {index}.",
                "The prior-year CFPI index is unavailable for independent calculation." if code=="CFPI" else "Index-based and published rates agree within 0.01 percentage points.",0)
    return out
