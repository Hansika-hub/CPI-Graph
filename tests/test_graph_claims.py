from decimal import Decimal
import pytest
from pydantic import ValidationError
from cpigraph.claims import DriverClaimArgs, check_driver_claim, compare_published_rate, resolve_measure
from cpigraph.graph import CausalEdge, GraphError, add_causal_edge, add_external_node, build_structural, trace
from conftest import G


def args(code="FOOD", f="2026-09", t="2026-10"):
    return DriverClaimArgs(geography=G[0], sector=G[1], base_year=G[2], category_code=code, from_month=f, to_month=t)


def test_food_supported(conn):
    r = check_driver_claim(conn, args())
    assert r.verdict == "SUPPORTED" and r.provisional


def test_fuel_partly(conn):
    assert check_driver_claim(conn, args("FUEL")).verdict == "PARTLY"


def test_headline_fell_not_supported(conn):
    conn.execute("UPDATE observation SET index_value='104' WHERE category_code='FOOD' AND ref_month='2026-10'")
    conn.execute("UPDATE observation SET index_value='104.70' WHERE category_code='GEN' AND ref_month='2026-10'")
    r = check_driver_claim(conn, args())
    assert r.verdict == "NOT_SUPPORTED" and "did not rise" in r.reason


def test_missing_data_cannot_verify(conn):
    conn.execute("DELETE FROM observation WHERE category_code='FOOD' AND ref_month='2025-10'")
    r = check_driver_claim(conn, args())
    assert r.verdict == "CANNOT_VERIFY" and ("FOOD", "2025-10") in r.missing


def test_wrong_weight_blocks_breakdown(conn):
    conn.execute("UPDATE weight SET weight='45'")  # sums to 95, headline no longer reconciles
    assert check_driver_claim(conn, args()).verdict == "CANNOT_VERIFY"


def test_food_is_ambiguous_and_rates_differ(conn):
    assert len(resolve_measure(conn, "food")) == 2
    res = {c["category_code"]: c for c in compare_published_rate(conn, *G, "food", "2026-10", Decimal("13.73"))}
    assert res["FOOD"]["matches"] and not res["CFPI"]["matches"]


def test_bad_month_rejected():
    with pytest.raises(ValidationError):
        args(f="2026-9")


def test_graph_and_causal_grades(conn):
    gr = build_structural(conn, *G)
    add_external_node(gr, "CRUDE", "Crude petroleum (TOY)", "synthetic")
    add_causal_edge(gr, CausalEdge(source="CRUDE", target="FUEL", sign="+", lag_months=1, grade="C",
                                   evidence="domain hypothesis, unapproved"))
    paths = trace(gr, "CRUDE", "GEN")
    assert paths and paths[0]["weakest_grade"] == "C" and paths[0]["has_causal"]
    with pytest.raises(ValidationError):
        CausalEdge(source="CRUDE", target="FUEL", sign="+", lag_months=1, grade="B", n_obs=10, evidence="x")
    with pytest.raises(GraphError):
        add_causal_edge(gr, CausalEdge(source="NOPE", target="FUEL", sign="+", lag_months=0, grade="C", evidence="x"))
