"""Build and check the October 2026 All India Combined graph."""
import json
import argparse
from decimal import Decimal
from pathlib import Path
from dataclasses import asdict
from . import db, graph, claims, engine, fuel
from .importer import import_dir

SCOPE = ("All India", "Combined", 2024)
RELEASE = "CPI-2026-10"
SOURCE = "https://mospi.gov.in/uploads/latestreleasesfiles/1794480048335-Press%20Release%20of%20CPI%20for%20October%202026%20.pdf"
from .release_data import TABLE


def build(snapshot, conn):
    import_dir(conn, snapshot)
    row=conn.execute("SELECT release_id,published FROM release ORDER BY published DESC LIMIT 1").fetchone()
    if not row:
        raise ValueError("Missing snapshot release")
    release,published=row
    october=release==RELEASE
    table=TABLE if october else {}
    months=[r[0] for r in conn.execute("SELECT DISTINCT ref_month FROM observation WHERE release_id=? ORDER BY ref_month",(release,))]
    g = graph.build_structural(conn, *SCOPE)
    if (g.degree("CFPI")
            or set(g.predecessors("GENERAL")) != set(db.division_codes(conn))):
        raise ValueError("Expected 12 divisions and standalone CFPI")
    for u, v, edge in g.edges(data=True):
        edge.update(release_id=release, source_url=SOURCE if october else None)
        if not edge["weight"]:
            raise ValueError(f"Missing weight for {u}")
    g.graph.update(geography=SCOPE[0], sector=SCOPE[1], base_year=2024, release=release,published=published)
    with conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS published_rates(
            release_id TEXT REFERENCES release, category_code TEXT REFERENCES category,
            ref_month TEXT, yoy_pct TEXT, source_url TEXT, page INTEGER,
            PRIMARY KEY(release_id,category_code,ref_month))""")
        for month, (status, measures) in table.items():
            for code, (index, rate) in measures.items():
                obs = db.get_obs(conn, *SCOPE, code, month)
                if code == "CFPI" and not obs:
                    conn.execute("INSERT INTO observation VALUES (?,?,?,?,?,?,?,?)",
                                 (*SCOPE,code,month,index,RELEASE,status))
                    obs = db.get_obs(conn, *SCOPE, code, month)
                if not obs or obs.index != Decimal(index) or obs.status != status or obs.release_id != RELEASE:
                    raise ValueError(f"Release mismatch {code} {month}")
                prior = db.get_obs(conn, *SCOPE, code, engine.prev_year(month))
                if code == "GENERAL" and not prior:
                    raise ValueError("Missing headline comparison")
                if prior and abs(engine.yoy_pct(obs.index, prior.index)-Decimal(rate)) > Decimal("0.01"):
                    raise ValueError(f"Rate mismatch {code} {month}")
                conn.execute("INSERT OR REPLACE INTO published_rates VALUES (?,?,?,?,?,1)",
                             (RELEASE,code,month,rate,SOURCE))
    for code in g:
        values = {}
        for month in months:
            obs = db.get_obs(conn, *SCOPE, code, month)
            if not obs:
                if code == "CFPI" and month not in table:
                    continue
                raise ValueError(f"Missing {code} {month}")
            values[month] = dict(index=str(obs.index),status=obs.status,release_id=obs.release_id)
            if month in table and code in table[month][1]:
                prior = db.get_obs(conn, *SCOPE, code, engine.prev_year(month))
                values[month].update(published_yoy=TABLE[month][1][code][1],source_url=SOURCE,
                                     page=1, recalculated_yoy=engine.yoy_pct(obs.index,prior.index) if prior else None)
        g.nodes[code]["observations"] = values
    if not all(r["ok"] for r in engine.reconcile_all(conn,*SCOPE)):
        raise ValueError("Headline reconstruction failed")
    # Reuse the compiled classification, including descendants below divisions.
    import sqlite3
    from contextlib import closing
    path=Path(__file__).resolve().parents[2]/"history/history.sqlite"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as history:
        for code,name,level,parent,w in history.execute("""SELECT c.code,c.name,c.level,c.parent,b.pct
            FROM category c LEFT JOIN basket_weight b ON b.code=c.code AND b.geography='All India' AND b.sector='Combined'"""):
            if code not in g:
                g.add_node(code,name=name,kind=level)
            if parent and not g.has_edge(code,parent):
                g.add_edge(code,parent,family="structural",rel="part_of",grade="A",source="MoSPI category codes")
            g.nodes[code]["headline_weight_pct"]=w
        g.graph["measure_rules"]=[dict(operation=o,unit=u,months_back=m,requires_weight=bool(w))
            for o,u,m,w in history.execute("SELECT * FROM measure_rule")]
    g.nodes["CFPI"]["additive_to_headline"]=False
    return g


def report(conn, g):
    def driver(code):
        return asdict(claims.check_driver_claim(conn, claims.DriverClaimArgs(
            geography=SCOPE[0],sector=SCOPE[1],base_year=2024,category_code=code,
            from_month="2026-09",to_month="2026-10")))
    from .questions import cards
    return dict(answers=cards(conn,g),fuel=fuel.report(g),scope=g.graph,nodes=dict(g.nodes(data=True)),
                edges=[dict(source_code=u,target_code=v,**e) for u,v,e in g.edges(data=True)],
                food_inflation_candidates=claims.resolve_measure(conn,"food inflation"),
                food_driver=driver("01"),cfpi_driver=driver("CFPI"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",type=Path)
    folder = parser.parse_args().snapshot
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)/"official.sqlite"
        conn = db.connect(str(path))
        try:
            result = report(conn,build(folder,conn))
        finally:
            conn.close()
        path.replace(folder/path.name)
        (folder/"graph.json").write_text(json.dumps(result,default=str,indent=2))
        print(result["food_inflation_candidates"])
        print(result["food_driver"]["verdict"], result["food_driver"]["category_change_pp"])
        print(result["cfpi_driver"]["verdict"], result["cfpi_driver"]["reason"])
        print("Crude oil and headline inflation:", result["fuel"]["verdict"])
        for path in result["fuel"]["paths"]:
            a,b,c = path["edges"]
            print(f"Crude → WPI Fuel → {result['nodes'][b['to']]['name']} → CPI. "
                  f"Matched monthly changes at zero lag: {a['n_obs']} then {b['n_obs']}. "
                  f"Minimum per proposed link: {result['fuel']['min_pairs']}.")
