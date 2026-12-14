import json
import sqlite3

import pytest

from cpigraph.cli import main
from cpigraph.ontology import build


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "snapshot.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript("""
          create table category(code text, level text);
          create table observation(code text);
          create table shipment(destination text);
          create table warehouse(location_id text);
          create table retailer(store_number text);
          insert into category values ('ALL', 'root'), ('A', 'division'), ('B', 'division'),
            ('A/1', 'item'), ('B/1', 'item');
          insert into observation values ('A'), ('A'), ('B'), ('B');
          insert into shipment values ('N'), ('N'), ('S'), ('S');
          insert into warehouse values ('N'), ('S');
          insert into retailer values ('N'), ('S');
        """)
    return path


def test_offline_cli_preserves_source_and_covers_candidates(source, capsys):
    original = source.read_bytes()
    main(["build-ontology", str(source), "--version", "v1"])
    result = json.loads(capsys.readouterr().out)
    assert result["provenance"]["dataset_version"] == "v1"
    assert result["hierarchies"][0]["root"] == "ALL"
    assert len(result["hierarchies"][0]["edges"]) == 4
    assert sorted(entry["decision"] for entry in result["join_candidates"]) == [
        "accepted", "not_evaluated", "not_evaluated",
    ]
    assert {edge["rel"] for edge in result["graph"]["edges"]} == {"candidate_join", "part_of", "has_column"}
    assert source.read_bytes() == original


@pytest.mark.parametrize("selection, decisions", [
    (2, ["rejected", "accepted"]), (0, ["abstained", "abstained"]), (99, ["not_evaluated", "not_evaluated"]),
])
def test_model_is_only_called_for_ambiguity_and_cannot_create_an_edge(source, selection, decisions):
    class Model:
        calls = 0

        def generate(self, prompt, data, schema):
            self.calls += 1
            assert {tuple(row["source"]) for row in json.loads(data)} == {("shipment", "destination")}
            return json.dumps({"candidate": selection, "reason": "fixture"})

    model = Model()
    artifact = build(source, "v1", model=model)
    assert model.calls == 1
    assert [row["decision"] for row in artifact["join_candidates"] if row["source"][0] == "shipment"] == decisions


def test_semantic_draft_remains_pending_and_rejects_invented_tables(source):
    class Model:
        def generate(self, prompt, data, schema):
            if "candidate" in schema["properties"]:
                return '{"candidate": 0, "reason": "insufficient evidence"}'
            return json.dumps({"entities": [
                {"table": "category", "label": "Category", "description": "Classification catalogue"},
                {"table": "invented", "label": "Fake", "description": "Fake"},
            ]})

    result = build(source, "v1", model=Model(), semantic_labels=True)["semantic_ontology"]
    assert result["rejected_tables"] == ["invented"]
    assert result["proposals"][0]["validation"] == "semantic_review_pending"
