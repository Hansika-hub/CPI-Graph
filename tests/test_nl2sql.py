"""Keep model-generation tests separate from deterministic execution tests."""
import json
import sqlite3

import pytest

from cpigraph import nl2sql, workspace
from cpigraph.gemini import GeminiClient


@pytest.fixture
def sample():
    con = sqlite3.connect(":memory:")
    con.executescript("""
      CREATE TABLE category(code TEXT,level TEXT,name TEXT,parent TEXT);
      CREATE TABLE cpi(code TEXT,month TEXT,idx TEXT,inflation TEXT,file TEXT);
      CREATE TABLE scoped_index(geography TEXT,sector TEXT,code TEXT,month TEXT,idx TEXT,inflation TEXT,file TEXT);
      CREATE VIEW all_cpi AS
      SELECT 'All India' geography,'Combined' sector,code,month,idx,inflation,file FROM cpi
      UNION ALL SELECT * FROM scoped_index;
      CREATE TABLE private(secret TEXT);
      INSERT INTO private VALUES ('never return');
      INSERT INTO category VALUES ('01','division','Food',NULL),('01.1','group','Group','01'),('01.1.1','class','Class','01.1'),('01.1.1.1','sub_class','Subclass','01.1.1');
      INSERT INTO cpi VALUES ('01','2026-09','110','12.2','national.json');
      INSERT INTO scoped_index VALUES ('State A','Rural','01','2026-09','103','9.5','a.json'),
      ('State B','Rural','01','2026-09','105','10.2','b.json'),
      ('State B','Urban','01','2026-09','106','8.2','b-urban.json');
    """)
    yield con
    con.close()


def test_numeric_order_cross_geography(sample):
    cols, rows, reads = nl2sql.execute(sample,
        "SELECT geography,CAST(inflation AS REAL) AS yoy FROM all_cpi "
        "WHERE sector='Rural' ORDER BY yoy DESC", 100)
    assert cols == ["geography", "yoy"]
    assert rows == [["State B", 10.2], ["State A", 9.5]]
    assert "all_cpi" in reads
    assert nl2sql.execute(sample, "SELECT COUNT(*) AS n FROM category", 100)[1] == [[4]]
    with pytest.raises(ValueError):
        nl2sql.execute(sample, "SELECT 99 FROM category", 100)


def test_recursive_hierarchy_and_multi_sector(sample):
    assert nl2sql.execute(sample, """
       WITH RECURSIVE d(code,level) AS (
           SELECT code,level FROM category WHERE code='01'
           UNION ALL SELECT c.code,c.level FROM category c JOIN d ON c.parent=d.code
       ) SELECT count(DISTINCT code) AS sub_count FROM d WHERE level='sub_class'
    """.strip(), 100)[1] == [[1]]
    result = nl2sql.execute(sample, """SELECT r.geography,
       round(cast(u.inflation as real)-cast(r.inflation as real),2) AS gap_pp
       FROM all_cpi r JOIN all_cpi u USING(geography,code,month)
       WHERE r.sector='Rural' AND u.sector='Urban'""", 100)
    assert result[1] == [["State B", -2.0]]


@pytest.mark.parametrize("sql", [
    "DELETE FROM category", "PRAGMA user_version", "ATTACH DATABASE ':memory:' AS side",
    "WITH t AS (SELECT 1) DELETE FROM category",
    "SELECT * FROM category; DELETE FROM category",
    "SELECT * FROM private", "SELECT name FROM sqlite_master",
    "SELECT load_extension('x') FROM category",
    "SELECT randomblob(1000000) FROM category",
    "SELECT 99",
])
def test_denied_sql_and_no_mutation(sample, sql):
    with pytest.raises(ValueError):
        nl2sql.execute(sample, sql, 100)
    assert sample.execute("SELECT count(*) FROM category").fetchone()[0] == 4
    assert sample.execute("SELECT secret FROM private").fetchone()[0] == "never return"


def test_row_limit_and_no_silent_truncation(sample):
    with pytest.raises(ValueError, match="row limit"):
        nl2sql.execute(sample, "SELECT * FROM all_cpi", 2)


def test_query_limits_and_output_format(sample):
    with pytest.raises(ValueError, match="distinct aliases"):
        nl2sql.execute(sample, "SELECT code, code FROM category", 100)
    with pytest.raises(ValueError, match="bounded SELECT"):
        nl2sql.execute(sample, "SELECT " + " "*8192 + "* FROM category", 100)
    with pytest.raises(ValueError, match="size"):
        nl2sql.execute(sample, "SELECT replace(code,'0','" + "x"*5000 + "') FROM category", 100)
    with pytest.raises(ValueError, match="invalid numeric"):
        nl2sql.execute(sample, "SELECT code,1e999 AS x FROM category", 100)


def test_prompt_uses_actual_db_geography(sample):
    prompt = nl2sql.prompt(sample)
    assert "State B|Rural|2026-09|2026-09|1" in prompt
    assert "01.1.1.1|sub_class|Subclass|01.1.1" in prompt
    assert "private(" not in prompt and "never return" not in prompt


def test_workspace_mode_publishes_actual_values_and_plan(monkeypatch):
    def provider(self, system, question, schema):
        assert schema == nl2sql.SCHEMA and "category(" in system and "All India|Rural" in system
        self.usage = {"totalTokenCount": 20}
        return json.dumps({"intent": "query", "sql": "SELECT geography, inflation, file FROM all_cpi WHERE code='GENERAL' AND geography='All India' AND sector='Rural' AND month='2026-09'", "reason": "discard this prose"})
    monkeypatch.setattr(GeminiClient, "generate", provider)
    result = workspace.run("September rural headline inflation", "nl2sql", "fixture")
    assert result["status"] == "ok", result
    assert result["route"] == "dynamic_sql" and result["completeness"] == "unverified"
    assert result["query_rows"][0][1] == "6.08"
    assert "6.08" in result["answer"] and "discard this prose" not in result["answer"]
    assert result["plan"]["sql"] in result["sql"]
    assert result["rows"] == 1 and result["usage"]["totalTokenCount"] == 20
    assert "fixture" not in json.dumps(result)


@pytest.mark.parametrize("plan", [
    {"intent": "outside", "sql": "", "reason": "Unsupported non-database request"},
    {"intent": "clarify", "sql": "", "reason": "Specify a definition"},
    {"intent": "query", "sql": "DROP TABLE category", "reason": ""},
    {"intent": "query", "sql": "SELECT inflation FROM cpi WHERE code='NOT_PRESENT'", "reason": ""},
])
def test_workspace_refuses_unsupported_and_empty(monkeypatch, plan):
    monkeypatch.setattr(GeminiClient, "generate", lambda *a: json.dumps(plan))
    result = workspace.run("A question", "nl2sql", "fixture")
    assert result["status"] == "error" and result["rows"] == 0
    assert "query_rows" not in result


def test_partial_external_evidence_is_labelled(monkeypatch):
    monkeypatch.setattr(GeminiClient, "generate", lambda *a: json.dumps(
        {"intent": "partial", "sql": "SELECT code,idx FROM cpi WHERE code='GENERAL' AND month='2026-09'", "reason": "External sources needed"}))
    result = workspace.run("Explain the external effects of inflation", "nl2sql", "fixture")
    assert result["status"] == "ok" and result["completeness"] == "partial"
    assert "Partial database evidence" in result["answer"]
    assert any("external evidence" in ref for ref in result["refs"])
