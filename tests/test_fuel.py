from pathlib import Path
import pytest
from cpigraph import fuel, db, official, graph
from cpigraph.agent import Investigator
from cpigraph.llm import OfflineLLM


def test_evidence():
    conn=db.connect()
    base=official.build(Path(__file__).resolve().parents[1]/"snapshots/october",conn)
    g=fuel.overlay(base)
    assert len(base)==669 and len(g)==671 and g.number_of_edges()==670
    paths=graph.trace(g,"CRUDE","GENERAL")
    assert {p["edges"][1]["to"] for p in paths}=={"04","07"}
    for path in paths:
        a,b,c=path["edges"]
        assert [a["grade"],b["grade"],c["grade"]]==["B","C","A"]
        assert a["n_obs"]==42 and b["n_obs"]==21
        assert a["checks"][0]["correlation"]==pytest.approx(0.5172106255)
        assert all(d["correlation"] is None for d in b["checks"])
    agent=Investigator(conn,g,OfflineLLM(),*official.SCOPE)
    for term,count in [("crude oil",3),("fuel",2)]:
        r=agent.run(f"Did {term} cause inflation in October 2026?")
        assert r.facts["verdict"]=="HYPOTHESIS_ONLY"
        assert len(r.facts["paths"][0]["edges"])==count


def test_lag_and_gaps():
    a={"2025-11":100,"2025-12":101,"2026-02":105}
    b={"2025-12":100,"2026-01":102}
    assert fuel.diagnostic(a,b,0)["n_obs"]==0
    assert fuel.diagnostic(a,b,1)["n_obs"]==1
    with pytest.raises(ValueError):
        fuel.diagnostic(a,b,-1)


def test_threshold():
    x={f"{2020+i//12}-{i%12+1:02}":100+i*i for i in range(25)}
    assert fuel.diagnostic(x,x,0)["correlation"]==pytest.approx(1)
    assert fuel.diagnostic(x,x,1)["correlation"] is None
