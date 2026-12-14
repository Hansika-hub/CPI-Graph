from contextlib import closing
from decimal import Decimal
import json
import sqlite3

import pytest

from cpigraph.history_paths import trace
from cpigraph.history_publication import check_hierarchy, load, publish, snapshot_digest
from cpigraph.history_qa import DB, ask
from cpigraph.pipeline.verify_release import verify


class Plan:
    def __init__(self, code, month, operation):
        self.payload = dict(code=code, end=month, operation=operation, start="")

    def generate(self, *_):
        return json.dumps(self.payload)


def test_published_edition_preserves_release_answers_and_oil_diagnostics(tmp_path):
    database = tmp_path / DB.name
    database.write_bytes(DB.read_bytes())
    seed = DB.with_name("semantic-publication.json")
    database.with_name(seed.name).write_bytes(seed.read_bytes())
    publication = load(database)
    with closing(sqlite3.connect(DB)) as con:
        parents = publication["hierarchy"]["parents"]
        check_hierarchy(con, parents)
        assert parents == dict(con.execute("SELECT code,parent FROM category WHERE parent IS NOT NULL"))
        old_paths, old_rows = trace(con, "2026-10")
        new_paths, new_rows = trace(con, "2026-10", publication=publication)
        assert old_paths == new_paths
        assert old_rows == [{k: v for k, v in row.items() if k not in {"source", "locator"}} for row in new_rows]
    for case in verify():
        question = case["Geography"] + " Combined CPI inflation"
        index_plan = Plan(case["Series"], case["Month"], "index")
        index = ask(question, index_plan, publication=publication)[0]
        assert Decimal(index.split(" · ")[-1].split()[0]) == Decimal(case["Index"])
        plan = Plan(case["Series"], case["Month"], "yoy")
        old, old_path, old_refs, _ = ask(question, plan)
        new, new_path, refs, _ = ask(question, plan, publication=publication)
        assert (old, old_path) == (new, new_path)
        assert refs[1:] == old_refs
        assert refs[0].startswith("Published YoY rule")
        assert abs(Decimal(new.split(" · ")[-1].split()[0].rstrip("%")) - Decimal(case["Published YoY %"])) <= Decimal("0.01")


def test_new_publications_supply_live_paths_and_stay_snapshot_bound(tmp_path):
    database = tmp_path / DB.name
    database.write_bytes(DB.read_bytes())
    digest = snapshot_digest(database)
    parents = dict(json.loads(DB.with_name("semantic-publication.json").read_text())["sections"]["hierarchy"]["parents"])
    parents["01.1.1.1.1.01"] = "01.1.1"
    publish(database, "hierarchy", {"parents": parents}, digest=digest)
    endpoints = ["1204010001", "07"]
    publish(database, "economic:" + ":".join(endpoints),
            {"endpoints": endpoints, "document": {"source": "fixture", "locator": "page 1"}}, digest=digest)
    publication = load(database)
    plan = Plan("01.1.1.1.1.01", "2026-10", "index")
    assert ask("Rice index", plan, database, publication=publication)[1] != ask("Rice index", plan, database)[1]
    with closing(sqlite3.connect(database)) as con:
        paths, rows = trace(con, "2026-10", publication=publication)
        assert any(path.startswith("Crude petroleum → Transport → Headline CPI") for path in paths)
        assert any(row.get("source") == "fixture" for row in rows)
        con.execute("CREATE TABLE snapshot_change(id INTEGER)")
    assert load(database) == {}
    with pytest.raises(ValueError, match="snapshot changed"):
        publish(database, "hierarchy", {"parents": parents}, digest=digest)
