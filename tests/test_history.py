from pathlib import Path
import json,sqlite3
import pytest
import networkx as nx
from cpigraph.pipeline.build_history import category,hierarchy

folder=Path(__file__).resolve().parents[1]/"history"

def test_official_item_parent():
    row=dict(code="01.1.1.1.1.01",item="Rice")
    assert category(row)==("01.1.1.1.1.01","item","Rice","01.1.1.1")
    assert category(dict(code=None,division="CPI (General)"))[-1] is None

def test_hierarchy_rejects_orphan_and_cycle():
    for parent in ["missing","01"]:
        with pytest.raises(ValueError):
            hierarchy({"GENERAL":("headline","General",None),"01":("division","Food",parent)},{})

def test_historical_edition():
    conn=sqlite3.connect((folder/'history.sqlite').as_uri()+'?mode=ro',uri=True)
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert conn.execute("SELECT series,count(*) FROM cpi WHERE month<='2026-10' GROUP BY series ORDER BY series").fetchall()==[("Back",144),("Current",14696)]
    assert conn.execute("SELECT count(*) FROM wpi WHERE code='1204010001' AND month<='2026-10'").fetchone()[0]==43
    assert conn.execute("SELECT count(*) FROM category WHERE weight_pct IS NOT NULL").fetchone()[0]==12
    g=nx.read_graphml(folder/'basket.graphml')
    assert len(g)==668 and g.number_of_edges()==667
    assert nx.shortest_path(g,'01.1.1.1.1.01','GENERAL')==['01.1.1.1.1.01','01.1.1.1','01.1.1','01.1','01','GENERAL']
    assert not g.edges['01.1.1.1.1.01','01.1.1.1'].get('weight_pct')
    a=json.loads((folder/'audit.json').read_text())
    assert len([m for m in a['months'] if m['month']<='2026-10'])==22
    assert sum(m['residual_pp'] is not None for m in a['months'] if m['month']<='2026-10')==10
    assert a['diagnostics']['crude_to_fuel'][0]['n_obs']>=42
    assert a['diagnostics']['fuel_to_04'][0]['n_obs']>=21
    conn.close()
