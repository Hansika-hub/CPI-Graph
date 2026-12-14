import json
import pytest
from cpigraph.history_qa import ask

def run(op,code="GENERAL",end="2026-10",start="",q="test"):
    class Fake:
        def generate(self,system,user,schema):
            assert "Rice" in system and "Crude Petroleum" in system
            return json.dumps(dict(operation=op,code=code,start=start,end=end))
    return ask(q,Fake())

def test_read():
    assert "55.10" in run("index",end="2013-01")[0]
    assert "8.50%" in run("yoy","01")[0]
    assert "3.1316" in run("contribution","01")[0]
    assert len(run("mom","01.1.1.1.1.01")[1])==6
    assert "WPI" in run("change","1204010001",start="2024-01")[0]


@pytest.mark.parametrize(("label", "expected"), [
    ("October 2026", "2026-10"),
    ("Oct 2026", "2026-10"),
    ("September", "2026-09"),
    ("2026-10", "2026-10"),
])
def test_normalize_month_label(label, expected):
    from cpigraph.history_qa import normalize_month_label
    assert normalize_month_label(label, "2026") == expected


def test_named_month_change_plan():
    class NaturalMonthPlanner:
        def generate(self, *_):
            return json.dumps(dict(operation="decomposition", code="GENERAL",
                                   start="September", end="October 2026"))
    answer, _, _, plan = ask(
        "Which division contributed most to the rise in All India Combined headline inflation from September to October 2026?",
        NaturalMonthPlanner())
    assert "Food and beverages" in answer and "+0.4180 pp" in answer
    assert plan["start"] == "" and plan["end"] == "2026-10"


def test_decomposition_checks_and_recovers(monkeypatch):
    from decimal import Decimal
    from cpigraph import decomposition

    answer, _, refs, _ = run("decomposition")
    assert "Food and beverages" in answer and "+0.4180 pp" in answer
    assert any("Checked each division" in ref for ref in refs)

    original = decomposition.explain

    def disagreeing_bridge(con, end):
        bridge = original(con, end)
        first, second, *_ = bridge["rows"]
        first["delta_pp"] += Decimal("0.10")
        second["delta_pp"] -= Decimal("0.10")
        return bridge

    monkeypatch.setattr(decomposition, "explain", disagreeing_bridge)
    answer, _, refs, _ = run("decomposition")
    assert "Headline YoY change +0.5398 pp" in answer
    assert any("item weights produced different results" in ref for ref in refs)
    assert any("Recovered headline change" in ref for ref in refs)

@pytest.mark.parametrize("args",[("index","bad"),("index","GENERAL","2026-13"),
    ("contribution","GENERAL"),("yoy","01","2025-10"),("outside",),("clarify",),
    ("index","GENERAL","2026-11")])
def test_refusal(args):
    with pytest.raises(ValueError):
        run(*args)

def test_gemini_panel(monkeypatch):
    from pathlib import Path
    from cpigraph.gemini import GeminiClient
    app = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("GEMINI_API_KEY","dummy")
    monkeypatch.setattr(GeminiClient,"generate",lambda *a: json.dumps(
        dict(operation="yoy",code="01",start="",end="2026-10")))
    ui = app.AppTest.from_file(str(Path(__file__).resolve().parents[1]/"examples/live_app.py"),default_timeout=45).run()
    ui.radio[0].set_value("Gemini").run()
    ui.toggle[0].set_value(True).run()
    ui.text_input[0].set_value("Food and beverages inflation October 2026")
    ui.button[0].click().run()
    assert not ui.exception
    assert "8.50%" in ui.subheader[0].value

def test_oil_paths():
    q="Did crude oil cause inflation?"
    result,paths,refs,_=run("oil_path","1204010001",q=q)
    assert "HYPOTHESIS_ONLY" in result and len(paths)==2
    assert any("n=42" in ref and "0.517" in ref for ref in refs)
    assert sum("Too few pairs" in ref for ref in refs)==8
    early=run("oil_path","1204010001","2025-01",q=q)[2]
    assert all("r=" not in ref for ref in early)
    with pytest.raises(ValueError):
        run("oil_path","1204010001","2024-12",q=q)
    with pytest.raises(ValueError):
        run("yoy",q=q)
