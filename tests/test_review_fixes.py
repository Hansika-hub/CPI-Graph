from contextlib import closing
from decimal import Decimal as D
import sqlite3
from pathlib import Path

import pytest
from cpigraph.decomposition import explain
from cpigraph.history_paths import trace,path_verdict
from cpigraph.history_qa import DB
from cpigraph.scoped import calculate,division_bridge


def test_all_scopes_close_and_have_distinct_weights():
    with closing(sqlite3.connect(DB)) as conn:
        scopes=list(conn.execute("SELECT DISTINCT geography,sector FROM basket_weight"))
        assert len(scopes)==6
        for scope in scopes:
            _,residual,rows=division_bridge(conn,*scope,"2026-10")
            assert len(rows)==12 and abs(residual)<D(".01")
        net,residual,rows=division_bridge(conn,"Tamil Nadu","Combined","2026-10")
        assert rows[0]["code"]=="01" and round(rows[0]["delta_pp"],3)==D(".522")
        for m,expected in [("2026-10","6.62"),("2026-09","6.08")]:
            assert round(calculate(conn,"All India","Rural","GENERAL",m,"yoy")[0],2)==D(expected)


def test_momentum_base_and_signed_offsets():
    with closing(sqlite3.connect(DB)) as conn:
        bridge=explain(conn,"2026-10")
    rows={r["code"]:r for r in bridge["rows"]}
    assert all(abs(r["delta_pp"]-r["momentum_pp"]-r["base_effect_pp"])<D("1e-20") for r in rows.values())
    assert round(rows["01"]["share_gross_rises_pct"],1)==D("58.3")
    assert rows["13"]["momentum_pp"]<0 and rows["13"]["base_effect_pp"]<0


def test_relational_and_graph_paths_and_grade_transition():
    with closing(sqlite3.connect(DB)) as conn:
        assert trace(conn,"2026-10",graph_access=False)==trace(conn,"2026-10")
    assert path_verdict([dict(lag_months=0,grade=g) for g in ("B","C","C")])=="HYPOTHESIS_ONLY"
    assert path_verdict([dict(lag_months=0,grade=g) for g in ("B","B","C")])=="ASSOCIATION"


def test_november_rollover(tmp_path,monkeypatch):
    import zipfile,json,shutil
    from cpigraph.pipeline import build_history as build
    raw=tmp_path/"raw"
    with zipfile.ZipFile(DB.parent/"sources.zip") as z:
        z.extractall(raw)
    # Synthetic new release for ingestion only. Never overwrite release fixtures.
    for p in raw.glob("Current-2026-10-*.json"):
        new=p.with_name(p.name.replace("2026-10","2026-11"))
        obj=json.loads(p.read_bytes())
        for r in obj["data"]: r["month"]="November"
        new.write_text(json.dumps(obj))
        new.with_suffix(".url").write_text("fixture://november")
    monkeypatch.setattr(build,"RAW",raw)
    monkeypatch.setattr(build,"MONTHS",[*build.MONTHS,"2026-11"])
    monkeypatch.setattr(build,"OUT",tmp_path)
    build.build()
    with closing(sqlite3.connect(tmp_path/"history.sqlite")) as con:
        assert con.execute("SELECT MAX(month) FROM cpi").fetchone()==("2026-11",)
        assert con.execute("SELECT MAX(month) FROM wpi").fetchone()==("2026-10",)
        with pytest.raises(ValueError,match="cutoff"): trace(con,"2026-11")
