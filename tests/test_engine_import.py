import shutil
from decimal import Decimal
import pytest
from cpigraph import db
from cpigraph.engine import MissingEvidence, contribution_breakdown, reconcile_all
from cpigraph.importer import ImportValidationError, import_dir
from conftest import FIX, G


def test_contributions_sum_to_headline(conn):
    b = contribution_breakdown(conn, *G, "2026-10")
    assert abs(b.residual) < Decimal("1e-20")
    assert b.contributions["FOOD"].quantize(Decimal("0.0001")) == Decimal("6.9307")
    assert b.provisional


def test_reconcile_all_months(conn):
    assert all(r["ok"] for r in reconcile_all(conn, *G))


def test_missing_evidence_raises(conn):
    conn.execute("DELETE FROM observation WHERE category_code='FUEL' AND ref_month='2025-10'")
    with pytest.raises(MissingEvidence):
        contribution_breakdown(conn, *G, "2026-10")


def test_import_is_idempotent(conn):
    before = conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0]
    import_dir(conn, FIX)
    assert conn.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == before


def test_bad_weight_sum_rejected_and_nothing_written(tmp_path):
    d = tmp_path / "bad"
    shutil.copytree(FIX, d)
    text = (d / "weights.csv").read_text().replace(",FOOD,50,", ",FOOD,55,")
    (d / "weights.csv").write_text(text)
    c = db.connect()
    with pytest.raises(ImportValidationError):
        import_dir(c, d)
    assert c.execute("SELECT COUNT(*) FROM observation").fetchone()[0] == 0


def test_latest_vintage_wins(conn):
    conn.execute("INSERT INTO release VALUES ('toy-3','2026-12-14')")
    conn.execute("INSERT INTO observation VALUES ('Toyland','Combined',2024,'GEN','2026-10','110.90','toy-3','final')")
    assert db.get_obs(conn, *G, "GEN", "2026-10").status == "final"
