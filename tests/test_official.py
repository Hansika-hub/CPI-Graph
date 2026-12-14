from pathlib import Path
import pytest
from cpigraph import official, db, graph

snapshot = Path(__file__).resolve().parents[1]/"snapshots"/"october"


def test_official_graph():
    conn = db.connect()
    g = official.build(snapshot,conn)
    result = official.report(conn,g)
    assert len(g)==669 and len(result["edges"])==667
    assert graph.trace(g,"01","GENERAL") and not graph.trace(g,"CFPI","GENERAL")
    assert {x["category_code"] for x in result["food_inflation_candidates"]} == {"01","CFPI"}
    assert result["food_driver"]["verdict"]=="SUPPORTED"
    assert result["cfpi_driver"]["verdict"]=="CANNOT_VERIFY"
    assert conn.execute("SELECT count(*) FROM published_rates").fetchone()[0]==4
    assert conn.execute("SELECT count(*) FROM observation").fetchone()[0]==54
    for month, rate in [("2026-09","7.74"),("2026-10","8.94")]:
        obs = g.nodes["CFPI"]["observations"][month]
        assert obs["published_yoy"]==rate and obs["recalculated_yoy"] is None


def test_conflicting_cfpi():
    conn = db.connect()
    official.build(snapshot,conn)
    conn.execute("UPDATE observation SET index_value='100' WHERE category_code='CFPI'")
    with pytest.raises(ValueError,match="Release mismatch"):
        official.build(snapshot,conn)


def test_answer_guardrails():
    from cpigraph.questions import cards
    conn=db.connect()
    g=official.build(snapshot,conn)
    answers=cards(conn,g)
    assert answers["oil"]["verdict"]=="HYPOTHESIS ONLY"
    assert "77.4%" in answers["food"]["answer"]
    assert "8.94%" in answers["CFPI2026-10"]["answer"]
    assert answers["aggregate"]["verdict"]=="CANNOT VERIFY"
    g.edges["01","GENERAL",0]["grade"]="C"
    with pytest.raises(ValueError,match="disagree"):
        cards(conn,g)
    g.edges["01","GENERAL",0]["grade"]="A"
    conn.execute("DELETE FROM observation WHERE category_code='01' AND ref_month='2025-10'")
    with pytest.raises(ValueError,match="Missing"):
        cards(conn,g)
