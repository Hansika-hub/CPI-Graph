from decimal import Decimal
from pathlib import Path
import pytest
from cpigraph.viz import evidence_rows, waterfall_data
from conftest import G


def test_waterfall_closes(conn):
    w = waterfall_data(conn, *G, "2026-09", "2026-10")
    assert w["steps"][0][0] == "FOOD" and abs(w["residual"]) < Decimal("1e-20")
    assert w["start"] + sum(s[2] for s in w["steps"]) + w["residual"] == w["end"]


def test_evidence_rows_flag_missing(conn):
    conn.execute("DELETE FROM observation WHERE category_code='FOOD' AND ref_month='2025-10'")
    row = next(r for r in evidence_rows(conn, *G, "2026-09", "2026-10") if r["division"] == "FOOD")
    assert row["2025-10"] == "MISSING" and row["source_page"] == "synthetic"


def test_app_runs_and_shows_verdict():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "examples/app.py"), default_timeout=30).run()
    assert not at.exception
    at.button[0].click().run()
    assert not at.exception and any("SUPPORTED" in s.value for s in at.success)
    at.sidebar.checkbox[1].check().run()  # failure demo toggle
    at.button[0].click().run()
    assert not at.exception and any("CANNOT_VERIFY" in i.value for i in at.info)
