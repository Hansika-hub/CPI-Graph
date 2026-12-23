"""Verify the additive archive and its default routing independently of Gemini."""
import hashlib
import json
import sqlite3
from contextlib import closing
from zipfile import ZipFile

from cpigraph import workspace
from cpigraph.gemini import GeminiClient


def test_expanded_archive_preserves_original_and_source_provenance():
    original, expanded = workspace.DB, workspace.EXPANDED_DB
    manifest = json.loads(expanded.with_name("expansion_manifest.json").read_text())
    assert hashlib.sha256(original.read_bytes()).hexdigest() == manifest["source_sha256"]
    assert hashlib.sha256(expanded.read_bytes()).hexdigest() == manifest["expanded_sha256"]
    with closing(sqlite3.connect(expanded.as_uri() + "?mode=ro", uri=True)) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
        con.execute("ATTACH DATABASE ? AS original", (original.as_uri() + "?mode=ro",))
        for table in ("category", "cpi", "wpi", "basket_weight", "measure_rule",
                      "scoped_index", "source"):
            assert not con.execute(
                f"SELECT * FROM original.{table} EXCEPT SELECT * FROM main.{table}"
            ).fetchall()
        assert con.execute("SELECT COUNT(*) FROM all_cpi").fetchone() == (37784,)
        assert con.execute("SELECT COUNT(*) FROM original.all_cpi").fetchone() == (16840,)
        assert con.execute("""SELECT COUNT(DISTINCT geography) FROM all_cpi
            WHERE month='2026-09' AND sector='Combined' AND code='GENERAL'
              AND geography<>'All India' AND inflation IS NOT NULL""").fetchone() == (36,)
        assert con.execute("""SELECT COUNT(DISTINCT geography) FROM all_cpi
            WHERE month='2026-08' AND sector='Rural' AND code='01'
              AND geography<>'All India' AND idx IS NOT NULL""").fetchone() == (35,)
        assert con.execute("""SELECT COUNT(DISTINCT month) FROM all_cpi
            WHERE geography='Tamil Nadu' AND sector='Combined' AND code='GENERAL'
              AND month BETWEEN '2026-01' AND '2026-10' AND idx IS NOT NULL""").fetchone() == (10,)
        with ZipFile(expanded.with_name("expanded-sources.zip")) as archive:
            assert archive.testzip() is None
            sources = con.execute("SELECT file,url,sha256 FROM source WHERE file LIKE 'expanded-%'").fetchall()
            assert sources
            for file, url, digest in sources:
                assert hashlib.sha256(archive.read(file)).hexdigest() == digest
                assert archive.read(file[:-5] + ".url").decode() == url


def test_dynamic_default_and_explicit_database_selection(monkeypatch):
    monkeypatch.delenv("CPIGRAPH_NL2SQL_DB", raising=False)
    def provider(self, system, question, schema):
        return json.dumps({"intent": "query", "reason": "", "sql":
            "SELECT COUNT(DISTINCT geography) AS state_count FROM all_cpi "
            "WHERE sector='Combined' AND code='GENERAL' AND month='2026-09' "
            "AND geography<>'All India' AND inflation IS NOT NULL"})
    monkeypatch.setattr(GeminiClient, "generate", provider)
    def query(**kwargs):
        result = workspace.run("Count states with September headline rates", "nl2sql", "fixture", **kwargs)
        assert result["status"] == "ok", result
        return result["query_rows"]
    assert query() == [[36]]
    assert query(database=workspace.DB) == [[1]]
    monkeypatch.setenv("CPIGRAPH_NL2SQL_DB", str(workspace.DB))
    assert query() == [[1]]
    assert query(database=workspace.EXPANDED_DB) == [[36]]
    monkeypatch.setenv("CPIGRAPH_NL2SQL_DB", "/missing/archive.sqlite")
    # The default replay must not consult the dynamic SQL override.
    replay = workspace.run(workspace.QUERIES["lookup"], "replay")
    assert replay["status"] == "ok" and replay["published"] == 6.09
